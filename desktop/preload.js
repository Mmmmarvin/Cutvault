'use strict';

const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('cutvaultBridge', {
  platform: process.platform,
  getPathForFile: file => {
    try {
      return webUtils.getPathForFile(file);
    } catch {
      return file?.path || '';
    }
  },
  chooseDialog: options => ipcRenderer.invoke('cutvault:chooseDialog', options),
  revealInFolder: filePath => ipcRenderer.invoke('cutvault:revealInFolder', filePath),
  openExternal: url => ipcRenderer.invoke('cutvault:openExternal', url),
  readClipboard: () => ipcRenderer.invoke('cutvault:readClipboard'),
  copyFilePaths: paths => ipcRenderer.invoke('cutvault:copyFilePaths', paths),
  startDrag: filePath => ipcRenderer.send('cutvault:startDrag', filePath),
  importCookieFile: payload => ipcRenderer.invoke('cutvault:importCookieFile', payload),
  openVerification: payload => ipcRenderer.invoke('cutvault:openVerification', payload),
  reportBusyState: state => ipcRenderer.send('cutvault:busyState', state),
  onVerificationSubmitted: cb => {
    const handler = (_, data) => cb(data);
    ipcRenderer.on('cutvault:verificationSubmitted', handler);
    return () => ipcRenderer.removeListener('cutvault:verificationSubmitted', handler);
  }
});
