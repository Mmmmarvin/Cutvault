"""Local NCM audio conversion. Source files are always opened read-only."""
import base64
from collections import deque
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import threading
import time

from Cryptodome.Cipher import AES
from Cryptodome.Util.Padding import unpad
from Cryptodome.Util.strxor import strxor

from .worker import emit, ffmpeg_path

MAGIC = b'CTENFDAM'
CORE_KEY = b'hzHRAmso5kInbaxW'
META_KEY = bytes.fromhex('2331346c6a6b5f215c5d2630553c2728')
MAX_BLOCK = 32 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
QUALITIES = {'auto', '320', '192'}


def source_details(raw):
    path = Path(raw).expanduser()
    if not path.is_absolute() or path.suffix.lower() != '.ncm':
        raise ValueError('请选择本机的 .ncm 文件')
    path = path.resolve(strict=True)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('所选路径不是普通文件')
    with path.open('rb') as source:
        if source.read(8) != MAGIC:
            raise ValueError('文件内容不是支持的 NCM 格式，或文件头已损坏')
    signature = dict(size=info.st_size, mtime_ns=info.st_mtime_ns, inode=info.st_ino, device=info.st_dev)
    identity = hashlib.sha256(json.dumps([str(path), signature], sort_keys=True).encode()).hexdigest()
    return dict(source_path=str(path), source_signature=signature, source_bytes=info.st_size,
                media_id=identity, extractor='LocalNCM', title=path.stem, author='本地音频',
                resource_note='保留原始 NCM 文件，转换结果另存为 MP3。')


def read_exact(source, size):
    if size < 0 or size > MAX_BLOCK:
        raise ValueError('NCM 数据块长度异常')
    data = source.read(size)
    if len(data) != size:
        raise ValueError('NCM 文件不完整或已截断')
    return data


def read_uint(source):
    return struct.unpack('<I', read_exact(source, 4))[0]


def decrypt_block(data, key):
    if not data or len(data) % 16:
        raise ValueError('NCM 加密信息长度异常')
    try:
        return unpad(AES.new(key, AES.MODE_ECB).decrypt(data), 16)
    except ValueError as error:
        raise ValueError('NCM 信息损坏或该格式版本暂不支持') from error


def read_header(source):
    if read_exact(source, 8) != MAGIC:
        raise ValueError('文件内容不是 NCM 格式')
    read_exact(source, 2)
    wrapped_key = bytes(value ^ 0x64 for value in read_exact(source, read_uint(source)))
    key = decrypt_block(wrapped_key, CORE_KEY)
    prefix = b'neteasecloudmusic'
    if not key.startswith(prefix) or len(key) <= len(prefix):
        raise ValueError('NCM 音频密钥格式暂不支持')
    key = key[len(prefix):]
    box = list(range(256))
    last = 0
    for index in range(256):
        last = (box[index] + last + key[index % len(key)]) & 255
        box[index], box[last] = box[last], box[index]
    stream = bytes(box[(box[j] + box[(box[j] + j) & 255]) & 255] for j in list(range(1, 256)) + [0])

    metadata, warning = {}, ''
    wrapped_meta = read_exact(source, read_uint(source))
    if wrapped_meta:
        try:
            decoded = bytes(value ^ 0x63 for value in wrapped_meta)
            prefix = b"163 key(Don't modify):"
            if not decoded.startswith(prefix):
                raise ValueError('metadata prefix')
            clear = decrypt_block(base64.b64decode(decoded[len(prefix):], validate=True), META_KEY)
            if not clear.startswith(b'music:'):
                raise ValueError('metadata type')
            metadata = json.loads(clear[6:])
            if not isinstance(metadata, dict):
                raise ValueError('metadata object')
        except (ValueError, UnicodeError):
            metadata, warning = {}, '歌曲信息无法读取，将使用原文件名。音频仍会尝试转换。'
    read_exact(source, 5)  # CRC32 and reserved byte.
    image_space, image_size = read_uint(source), read_uint(source)
    if image_size > image_space or image_space > MAX_BLOCK:
        raise ValueError('NCM 封面数据长度异常')
    cover = read_exact(source, image_size)
    read_exact(source, image_space - image_size)
    return stream, metadata, cover, warning


def audio_format(data):
    if data.startswith(b'fLaC'):
        return 'flac'
    if data.startswith(b'ID3') or (len(data) > 1 and data[0] == 255 and data[1] & 0xE0 == 0xE0):
        return 'mp3'
    raise ValueError('NCM 内的音频格式暂不支持或内容已损坏，目前支持 MP3 和 FLAC')


def collect_stderr(pipe, messages):
    try:
        for line in iter(pipe.readline, b''):
            messages.append(line.decode('utf-8', 'replace')[-2000:])
    finally:
        pipe.close()


def finish_process(process, reader):
    code = process.wait()
    reader.join(timeout=5)
    return code


def apply_tags(path, metadata, cover):
    from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TPE1, TALB, APIC, TRCK, TDRC
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    title, album = metadata.get('musicName'), metadata.get('album')
    artists = metadata.get('artist')
    if not isinstance(artists, list):
        artists = []
    names = [str(item[0]) for item in artists if isinstance(item, list) and item and isinstance(item[0], str)]
    if title:
        tags.add(TIT2(encoding=3, text=[str(title)[:1000]]))
    if album:
        tags.add(TALB(encoding=3, text=[str(album)[:1000]]))
    if names:
        tags.add(TPE1(encoding=3, text=names[:30]))
    if metadata.get('trackNumber'):
        tags.add(TRCK(encoding=3, text=[str(metadata['trackNumber'])[:30]]))
    if metadata.get('publishTime'):
        # NCM publishTime is milliseconds since the Unix epoch.
        try:
            year = time.gmtime(int(metadata['publishTime']) / 1000).tm_year
            if 1900 <= year <= 2200:
                tags.add(TDRC(encoding=3, text=[str(year)]))
        except (ValueError, TypeError, OverflowError):
            pass
    mime = 'image/jpeg' if cover.startswith(b'\xff\xd8\xff') else 'image/png' if cover.startswith(b'\x89PNG\r\n\x1a\n') else None
    if mime:
        tags.delall('APIC')
        tags.add(APIC(encoding=3, mime=mime, type=3, desc='Cover', data=cover))
    tags.save(path, v2_version=3)
    return names


def convert(raw, directory, quality='auto', expected=None):
    if quality not in QUALITIES:
        raise ValueError('请选择自动、320 kbps 或 192 kbps')
    details = source_details(raw)
    if expected and details['source_signature'] != expected:
        raise ValueError('源文件自加入任务后已变化，请重新选择文件再转换')
    source_path = Path(details['source_path'])
    output_dir = Path(directory)
    output_dir.mkdir(parents=True, exist_ok=True)
    # A task has its own directory. Keep a short basename for filesystem limits.
    basename = source_path.stem.encode('utf-8')[:180].decode('utf-8', 'ignore').rstrip('. ') or '音频'
    output = output_dir / (basename + '.mp3')
    partial = output_dir / '.conversion-output.partial'
    if output.exists() or partial.exists():
        raise ValueError('输出文件已存在，请创建新任务，已有文件已保留')
    ffmpeg = ffmpeg_path()
    messages = deque(maxlen=20)
    process = None
    started = time.monotonic()
    with source_path.open('rb') as source:
        stream, metadata, cover, warning = read_header(source)
        if warning:
            emit('warning', message=warning)
        audio_size = details['source_bytes'] - source.tell()
        encrypted = source.read(CHUNK_SIZE)
        if not encrypted:
            raise ValueError('NCM 文件中没有音频数据')
        mask = stream * (CHUNK_SIZE // 256)
        clear = strxor(encrypted, mask[:len(encrypted)])
        source_format = audio_format(clear)
        mode = 'copy' if quality == 'auto' and source_format == 'mp3' else 'libmp3lame'
        command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-xerror',
                   '-protocol_whitelist', 'pipe', '-f', source_format, '-i', 'pipe:0',
                   '-map', '0:a:0', '-vn', '-c:a', mode]
        if mode != 'copy':
            command += ['-b:a', ('320' if quality == 'auto' else quality) + 'k']
        command += ['-id3v2_version', '3', '-f', 'mp3', 'pipe:1']
        popen_extra = {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)} if os.name == 'nt' else {}
        with partial.open('xb') as target:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=target, stderr=subprocess.PIPE, **popen_extra)
            reader = threading.Thread(target=collect_stderr, args=(process.stderr, messages), daemon=True)
            reader.start()
            transferred = 0
            try:
                while clear:
                    process.stdin.write(clear)
                    transferred += len(clear)
                    elapsed = max(time.monotonic() - started, .001)
                    emit('progress', downloaded=transferred, total=audio_size, speed=transferred/elapsed,
                         phase='converting', eta=(audio_size-transferred)/(transferred/elapsed))
                    encrypted = source.read(CHUNK_SIZE)
                    clear = strxor(encrypted, mask[:len(encrypted)]) if encrypted else b''
                process.stdin.close()
                code = finish_process(process, reader)
            except BaseException:
                process.kill()
                process.wait()
                reader.join(timeout=5)
                raise
            target.flush()
            os.fsync(target.fileno())
        if code:
            raise ValueError('音频转换失败，文件可能损坏。' + ''.join(messages)[-1200:])
    if source_details(raw)['source_signature'] != details['source_signature']:
        raise ValueError('转换过程中源文件发生变化，请重新选择文件')
    names = apply_tags(partial, metadata, cover)
    emit('progress', phase='verifying')
    # Decode the entire generated MP3 before declaring success.
    verify_extra = {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)} if os.name == 'nt' else {}
    verify = subprocess.Popen([ffmpeg, '-v', 'error', '-xerror', '-nostdin', '-i', str(partial),
                               '-map', '0:a:0', '-f', 'null', '-'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **verify_extra)
    messages.clear()
    reader = threading.Thread(target=collect_stderr, args=(verify.stderr, messages), daemon=True)
    reader.start()
    if finish_process(verify, reader):
        raise ValueError('输出 MP3 未通过完整音频校验。' + ''.join(messages)[-1200:])
    from mutagen.mp3 import MP3
    audio = MP3(partial)
    if audio.info.length <= 0:
        raise ValueError('输出音频为空')
    # Publish without replacing an existing name. Some external disks lack hard links.
    try:
        os.link(partial, output)
    except OSError as error:
        if error.errno not in (errno.EOPNOTSUPP, errno.EPERM, errno.EXDEV, errno.ENOSYS):
            raise
        with partial.open('rb') as source, output.open('xb') as target:
            shutil.copyfileobj(source, target, CHUNK_SIZE)
            target.flush()
            os.fsync(target.fileno())
    result = {**details, 'title': str(metadata.get('musicName') or source_path.stem),
              'author': ' / '.join(names) or '未知歌手', 'duration': audio.info.length,
              'source_format': source_format, 'bitrate': audio.info.bitrate,
              'resource_note': '原音频为 MP3，已直接提取并保留歌曲信息。' if mode == 'copy' else
                               f'已转换为 {320 if quality == "auto" else quality} kbps MP3，保留歌曲信息。'}
    emit('result', metadata=result, files=[str(output)])


def run(raw, directory, quality, expected=None):
    try:
        convert(raw, directory, quality, expected)
        return 0
    except Exception as error:
        emit('error', code='ncm_conversion', message=f'转换失败：{error}。原始 NCM 文件已保留。', detail='')
        return 1
