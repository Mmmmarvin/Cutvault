"""Offline English -> Chinese Sound FX translator.

Translates:
1. All 1,337 Apple Final Cut Pro built-in Sound Effects (638 curated phrases + footsteps rules).
2. Any imported custom English SFX library (multi-word SFX phrases, parenthetical qualifiers,
   and 360+ commercial SFX vocabulary terms).
3. English folder names in the folder tree (e.g. '04. CLICKS' -> '04. CLICKS · 点击按键').

Files or folders that already contain Chinese characters are returned unchanged.
"""

from __future__ import annotations

import re

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

_APPLE_ROWS = """
adding machine=老式计算器
air hit fx=气流冲击音效
air pressure blast=压缩空气喷出
air reverse burst=倒放气流爆发
air valve blast=气阀喷气
air wrench=气动扳手
airplane biplane start=双翼飞机启动
airplane biplane take off=双翼飞机起飞
airplane jet engine revs=喷气发动机加速
airplane jet fighter in flight=喷气战斗机飞行
airplane jet fighter pass=喷气战斗机飞过
airplane jet start interior=喷气飞机启动（机舱内）
airplane jet take off=喷气飞机起飞
airplane jet taxi=喷气飞机地面滑行
airplane landing skid=飞机降落打滑
airplane prop big pass=大型螺旋桨飞机飞过
airplane prop land=螺旋桨飞机降落
airplane prop pass=螺旋桨飞机飞过
airplane prop start and stop=螺旋桨飞机启动和熄火
airport=机场环境声
alarm=警报声
alarm clock=闹钟铃声
alarm wristwatch=手表闹铃
all aboard=上车广播
alligator growl=鳄鱼低吼
amusement park roller coaster=游乐园过山车
answering machine=电话答录机
answering machine beep=电话答录机提示音
appear crystal=晶莹入场音效
appear dark groan=低沉呻吟入场音效
appear whine=尖啸入场音效
arrow body impact=箭击中身体
arrow wood impact=箭射中木头
ascending=上升音效
auto close door exterior=关车门（车外）
auto close door interior=关车门（车内）
auto close trunk=关后备箱
auto compact interior drive=小型车行驶（车内）
auto compact interior start drive=小型车启动并驶出（车内）
auto compact pass=小型车驶过
auto compact pull away=小型车驶离
auto compact pull up=小型车驶近并停下
auto compact start stop=小型车启动和熄火
auto crash concrete=汽车撞上混凝土
auto crash crush=车身撞击挤压
auto crash metal=汽车撞击金属
auto crash roll down hill=汽车翻滚下坡
auto crash telephone pole=汽车撞上电线杆
auto garage shop=汽车修理厂环境声
auto open door exterior=开车门（车外）
auto open door interior=开车门（车内）
auto open trunk=开后备箱
auto parking brake on=拉起手刹
auto parking break off=松开手刹
auto police pass=警车驶过
auto police pull away=警车驶离
auto race multiple pass=多辆赛车驶过
auto race single pass=单辆赛车驶过
auto skid=汽车打滑
auto start and fail=汽车启动失败
auto suv interior gravel drive=越野车在碎石路行驶（车内）
auto suv interior pull up gravel=越野车在碎石路停车（车内）
auto suv pass gravel=越野车从碎石路驶过
auto suv pull away gravel=越野车从碎石路驶离
auto vintage big pass=老式大型车驶过
auto vintage big pull away=老式大型车驶离
auto vintage big pull up=老式大型车驶近并停下
auto vintage big start stop=老式大型车启动和熄火
auto vintage sports pass=老式跑车驶过
auto vintage sports pull away=老式跑车驶离
auto vintage sports pull up=老式跑车驶近并停下
auto vintage sports start stop=老式跑车启动和熄火
auto wipers=汽车雨刮器
automobile crash fx=汽车碰撞音效
baby cooing=宝宝咿呀声
baby cry=婴儿哭声
balloon blow up=吹气球
balloon fly around=气球到处飞
balloon pop=气球爆开
balloon release air=气球放气
bank=银行环境声
barn yard=农家院环境声
baseball bat=棒球球棒声
baseball catch=棒球接球声
baseball game=棒球比赛现场
baseball vendor=棒球场小贩
bass fx=低音音效
basketball backboard=篮球撞篮板
basketball bounce=篮球弹地
basketball bounce in gym=体育馆里篮球弹地
basketball dribble=篮球运球
basketball game=篮球比赛现场
basketball lay up=篮球上篮
basketball net swish=篮球空心入网
basketball rim=篮球碰篮筐
basketball slam dunk=篮球扣篮
bathtub drain=浴缸排水
bathtub drip=浴缸滴水
bathtub fill=给浴缸放水
beach fx=海滩音效
beach with children=海滩上的孩子
bear roar=熊吼声
bee swarming fx=蜂群嗡鸣
bell buoy=浮标铃声
bell church=教堂钟声
bell fire alarm=火警铃声
bell school exterior=学校铃声（室外）
bell school interior=学校铃声（室内）
bell small=小铃铛
bell transition=铃声转场
bicycle horn=自行车喇叭
bicycle pass=自行车骑过
bicycle ride=骑自行车
billiards=打台球
bird blackbird=乌鸫叫声
bird chicken=鸡叫声
bird crow=乌鸦叫声
bird dove=鸽子叫声
bird duck=鸭子叫声
bird flying=鸟飞过
bird geese=鹅群
bird hummingbird=蜂鸟
bird loon=潜鸟叫声
bird owl=猫头鹰叫声
bird rooster=公鸡打鸣
bird seagull=海鸥叫声
bird sparrow=麻雀叫声
birds fx=鸟鸣音效
boat canoe=独木舟
boat drive=船只行驶
boat exterior=船只（船外）
boat fog horn=船舶雾笛
boat interior=船只（船内）
boat pass=船驶过
boat pull away=船驶离
boat pull up=船驶近并停下
boat start stop=船只启动和熄火
boat storm=风暴中的船只
body hit=击打身体
bodyfall on concrete=摔倒在水泥地上
bodyfall on dirt=摔倒在泥地上
bodyfall on wood=摔倒在木地板上
bodyfall through glass=撞破玻璃摔落
boiling water=水烧开
bone break=骨头折断
bottle cork=瓶塞声
bottle pour=从瓶中倒出液体
bottle top=瓶盖声
box machine=装箱机
boxing match=拳击比赛
boxing spar=拳击对练
boxing speed bag=击打拳击速度球
breaking glass hit fx=玻璃碎裂撞击音效
breath female=女性呼吸声
breath male=男性呼吸声
brushing teeth=刷牙
bugle taps=军号熄灯曲
bullet=子弹音效
bullet impact body=子弹击中身体
bullet impact glass=子弹击中玻璃
bullet impact metal=子弹击中金属
bullet impact wood=子弹击中木头
bus close door=公交车关门
bus drive=公交车行驶
bus open door=公交车开门
bus pass=公交车驶过
bus pull away=公交车驶离
bus pull up=公交车驶近并停下
bus start stop=公交车启动和熄火
bus start stop interior=公交车启动和熄火（车内）
bus station=公交站环境声
busy room=热闹的室内环境
button hit fx=按钮触发音效
camera=相机声
can open=开罐声
cardboard box=纸箱声
cards=纸牌声
cartoon accent=卡通强调音效
cash register=收银机
cat hissing=猫哈气
cat meow=猫叫声
cat purring=猫打呼噜
cave and wind=洞穴风声
ceramic debris=陶瓷碎片
cereal milk=麦片加牛奶
cereal pour=倒麦片
chainsaw=电锯声
chimes=铃音
city=城市环境声
city fire engine sirens=城市消防车警笛
clank=金属碰响
click off fx=关闭咔哒音效
clock bell strike=时钟敲钟报时
clock cartoon=卡通时钟
clock cuckoo=布谷鸟钟
clock stopwatch=秒表声
clock tick=时钟滴答声
clock tower chimes=钟楼钟声
clothes=衣物声
coffee maker=咖啡机
coin drop=硬币落下
compressor fx=压缩机音效
computer keyboard=电脑键盘敲击
computer mouse=电脑鼠标声
computer printer=打印机声
construction=施工现场
control room strange=诡异的控制室环境声
conveyor=传送带
cough cartoon=卡通咳嗽声
country day=乡村白天环境声
country night=乡村夜晚环境声
cow moo external=牛叫声（室外）
cow moo internal=牛叫声（室内）
crank hit fx=曲柄撞击音效
crash cardboard=纸板撞击
crash computer monitor=显示器摔撞
crash glass=玻璃撞碎
crash glass and metal=玻璃与金属碰撞
crash glass bottle=玻璃瓶撞碎
crash junk=杂物撞击
crash lamp=灯具摔撞
crash metal=金属撞击
crash metal and debris=金属与碎屑撞击
crash metal and glass=金属与玻璃碰撞
crash metal and tumble=金属撞击翻滚
crash metal and wood=金属与木头碰撞
crash metal cans=金属罐碰撞
crash plastic=塑料撞击
crash rock=石块撞击
crash rock and glass=石块与玻璃碰撞
crash rock and wood=石块与木头碰撞
crash spray paint cans=喷漆罐碰撞
crash wood=木头撞击
crash wood and glass=木头与玻璃碰撞
crash wood and plastic=木头与塑料碰撞
crash wood and plastic small=轻微的木头与塑料碰撞
crash wood large=木头重撞
crickets fx=蟋蟀鸣叫
crowd angry=愤怒人群
crowd applause=人群鼓掌
crowd applause and cheer=人群鼓掌欢呼
crowd boo=人群喝倒彩
crowd cheer=人群欢呼
crowd festival=节庆现场人群声
crowd laughter=人群笑声
crowd walla=人群嘈杂声
crowd walla bar=酒吧人群嘈杂声
crowd walla children=孩子们的嘈杂声
crowd walla party=聚会人群嘈杂声
crowded hall=大厅人群嘈杂声
cry cartoon=卡通哭声
curtains=窗帘声
cymbal transition=镲片转场
debris dirt and dust=泥土与尘土碎屑
debris earth and hay=泥土与干草碎屑
debris fall=碎屑散落
debris glass=玻璃碎片
debris junk=杂物碎屑
debris metal=金属碎片
debris on wood=碎屑落在木面上
debris rocks and wood=石块与木料碎屑
debris rocks bricks=石块与砖块碎屑
debris wood=木头碎片
dentist drill=牙钻声
dentist suction=牙科吸唾器
dinosaur hiss=恐龙嘶嘶声
dinosaur scream=恐龙尖叫
dishes=碗碟声
dishes wash=洗碗碟
dog bark large=大狗叫声
dog bark medium=中型犬叫声
dog bark small=小狗叫声
dog drink=狗喝水
dog growl large=大狗低吼
dog growl medium=中型犬低吼
dog pant=狗喘气
dog whine large=大狗呜咽
door=门声
door buzz open=门禁响后开门
door cabinet=柜门声
door cage=笼门声
door garage=车库门声
door knob=门把手声
door knock=敲门
door locker=储物柜门声
door squeak=门吱呀声
doorbell=门铃
drag stone=拖动石头
drawer=抽屉声
drill hit fx=钻机撞击音效
drink=喝水声
drone air=气流感持续音
drone angelic mystery=神秘空灵持续音
drone bells=铃声氛围音
drone dark=阴暗持续音
drone dark and scary=阴森恐怖持续音
drone dark rising=渐升阴暗持续音
drone dark suspense=阴暗悬疑持续音
drone fx=持续氛围音
drone low dark=低沉阴暗持续音
drone low pulse=低频脉冲持续音
drone low tranquil=低沉宁静持续音
drone machine=机械持续鸣响
drone whine=尖啸持续音
drop object=物体落地
earthquake landslide rocks=地震滑坡落石
earthquake with debris=地震伴随碎屑散落
eat=吃东西
eerie drone=诡异持续音
egg=鸡蛋声
electric screwdriver fx=电动螺丝刀
electrical noise=电流杂音
electronic air hit fx=电子气流冲击
electronic hit fx=电子撞击音效
electronic shutter fx=电子快门音效
elephant=大象叫声
explosion=爆炸声
factory and machines=工厂机器环境声
factory hit fx=工厂撞击音效
fairground fx=游乐场音效
falling tree=树倒下
farm=农场环境声
file cabinet drawer=文件柜抽屉
file folder=文件夹声
filter sweep fx=滤波扫频音效
fire=火焰声
fire engine pull away=消防车驶离
fire extinguisher=灭火器声
fire oxygen mask=消防氧气面罩
fire scene=火灾现场
fireworks=烟花声
fireworks fx=烟花音效
flag=旗帜声
forest=森林环境声
forest day=森林白天环境声
forest night=森林夜晚环境声
forest stream river water=林间流水声
foyer=门厅环境声
frog=青蛙叫声
frying bacon=煎培根
garbage can lid=垃圾桶盖
gargle=漱口声
gas station bell=加油站铃声
gasoline engine fx=汽油发动机音效
gasp=倒吸一口气
generator room=发电机房环境声
glassware=玻璃器皿声
glassware ice=玻璃杯里的冰块
glassware toast=碰杯声
golf hit=高尔夫击球
golf tournament=高尔夫比赛现场
grasshopper fx=蚱蜢音效
grinder hit fx=研磨机撞击音效
groan female=女性呻吟声
groan male=男性呻吟声
grocery store=杂货店环境声
gym=体育馆环境声
hammer and nail=锤子敲钉子
hammer fx=锤击音效
handcuffs=手铐声
harp transition=竖琴转场
heartbeat=心跳声
heavy drag=拖动重物
hey cartoon=卡通喊声「嘿！」
hockey buzzer=冰球比赛蜂鸣器
hockey game=冰球比赛现场
hockey shot=冰球射门
hockey skate=冰球比赛滑冰声
horn fire engine=消防车喇叭
horror monsters=恐怖怪兽音效
horse eating hay=马吃干草
horse gallop on dirt=马在泥地上飞奔
horse gallop on gravel=马在碎石路上飞奔
horse snort=马喷鼻息
horse walking on concrete=马走过水泥地
horse walking on dirt=马走过泥地
horse walking on gravel=马走过碎石路
horse whinny=马嘶鸣
hospital=医院环境声
hospital heart monitor=医院心率监护仪
hospital ventilator=医院呼吸机
huh cartoon=卡通疑问声「啊？」
impact auto hood=撞击汽车引擎盖
impact bump=碰撞声
impact fall roll foliage=跌落并滚过枝叶
impact fall roll stairs=滚下楼梯
impact hit=撞击音效
impact hit reverb=撞击混响音效
impact knock=撞击敲响
impact laser hit=激光命中音效
impact metal=金属撞击音效
impact metal hit reverb=金属撞击混响
impact plastic and debris=塑料与碎屑撞击
impact rock=石块撞击音效
impact slap=拍击声
impact tree fall=树木倒地撞击
impact wood pile=撞击木堆
insect bee=蜜蜂嗡鸣
insect fly=苍蝇嗡鸣
insects crickets=蟋蟀虫鸣
jar lid=罐盖声
jet pack pass=喷气背包飞过
jet pack power down=喷气背包关机
jet pack start stop=喷气背包启动和关闭
jukebox=投币点唱机
jump rope=跳绳
jungle day=丛林白天环境声
jungle morning=丛林清晨环境声
jungle night=丛林夜晚环境声
kayak=皮划艇
kettle boil and whistle=水壶烧开鸣响
kiss=亲吻声
knife throw=飞刀音效
landslide=山体滑坡
laser gun fx=激光枪音效
latch=门闩声
laugh cartoon=卡通笑声
leopard snarl=豹子咆哮
lfe descending=超低频下沉音效
lfe hit impact=超低频撞击
lfe rumble=超低频轰鸣
lid close=合上盖子
lighter=打火机声
lion roar=狮吼声
liquid drops fx=液滴声
lock=锁具声
loose nut hit fx=松动螺母撞击音效
low frequency hit fx=低频冲击音效
luggage zip=行李箱拉链
machine fx=机器音效
machine hit fx=机械撞击音效
mall=商场环境声
marching band=行进乐队
marching soldiers=士兵列队行进
marsh=沼泽环境声
marsh day=沼泽白天环境声
marsh night=沼泽夜晚环境声
metal box=金属盒声
metal hit fx=金属敲击音效
microwave=微波炉
military battle modern=现代战场音效
military battle vietnam=越战战场音效
military battle ww2=二战战场音效
mining=采矿环境声
motor=电机声
motorcycle dirt pass=越野摩托驶过
motorcycle dirt pull away=越野摩托驶离
motorcycle dirt pull up=越野摩托驶近并停下
motorcycle dirt start stop=越野摩托启动和熄火
motorcycle drag pass=直线竞速摩托驶过
motorcycle drag pull away=直线竞速摩托驶离
motorcycle harley pass=哈雷摩托驶过
motorcycle harley pull away=哈雷摩托驶离
motorcycle harley pull up=哈雷摩托驶近并停下
motorcycle harley revs=哈雷摩托轰油门
motorcycle harley start stop=哈雷摩托启动和熄火
motorcycle horn=摩托车喇叭
motorcycle modern pass=现代摩托驶过
motorcycle modern pull away=现代摩托驶离
motorcycle modern pull up=现代摩托驶近并停下
motorcycle modern revs=现代摩托轰油门
motorcycle modern start stop=现代摩托启动和熄火
motorcycle police pass=警用摩托驶过
motorcycle police pull away=警用摩托驶离
motorcycle police pull up=警用摩托驶近并停下
mountain night=山间夜晚环境声
movement dark howl=阴暗嚎叫动效
movement pulse=脉冲动效
movement scrape hits=刮擦撞击动效
movie projector=电影放映机
night frogs and crickets=夜晚的蛙鸣与虫鸣
no cartoon=卡通喊声「不！」
nose blow=擤鼻涕
oh no cartoon=卡通惊呼「糟了！」
oh cartoon=卡通感叹声「哦！」
oooooo cartoon=卡通惊叹声「哦——」
oops cartoon=卡通惊呼「哎呀！」
orchestra warm up=管弦乐团热身
outdoor market=露天市场环境声
oven door=烤箱门
pencil sharpener=削铅笔
pencil writing=铅笔写字
photocopier=复印机
piano strings transition=钢琴琴弦转场
pig grunt=猪哼叫
pinball machine=弹珠台
plastic container=塑料容器声
playground=游乐场环境声
police dispatch=警方调度通话
police station=警察局环境声
radio aircraft garble=模糊的飞机无线电通话
radio am=调幅收音机
radio fm=调频收音机
radio short wave=短波收音机
radio tuning fx=收音机调台
rain=雨声
rain auto=车上听雨
rain heavy=大雨声
rain light=小雨声
ratchet fx=棘轮声
refrigerator door=冰箱门
restaurant=餐厅环境声
restaurant dining room=餐厅用餐区环境声
restaurant fx=餐厅音效
room tone=室内底噪
rope twirl=甩绳声
sander fx=砂磨机音效
sanding fx=打磨声
saw fx=锯切声
scanner beam=扫描光束音效
scary industrial=阴森工业氛围音
school cafeteria=学校食堂环境声
school gym=学校体育馆环境声
school library=学校图书馆环境声
school university=大学校园环境声
scuba dive=水肺潜水
sea lion bark=海狮叫声
servo=伺服电机
shave cream=剃须泡沫
shave razor=剃须刀声
shield door=防护门
shimmer motion=闪烁动效
shower=淋浴声
shower curtain=淋浴帘
sink drain=水槽排水
sink fill=给水槽放水
siren=警笛声
skateboard=滑板声
ski=滑雪声
slap=拍打声
smash glass=砸碎玻璃
sneeze=打喷嚏
sneeze cartoon=卡通喷嚏声
snore=打呼噜
soccer game=足球比赛现场
soccer kick=踢足球
space ship interior=飞船舱内环境声
space station ambience=空间站环境声
spray fx=喷雾声
stapler=订书机
steam fx=蒸汽声
strange machine=怪异机器声
styrofoam container=泡沫塑料容器声
subway idle=地铁列车停驻
subway interior=地铁车厢环境声
subway pull up and pull away=地铁进站和出站
subway station=地铁站环境声
sweep motion=扫过动效
swimming=游泳声
swimming pool=游泳池环境声
swish=嗖的一声
switch=开关声
sword=剑的音效
sword impact=剑刃碰撞
taxi call=叫出租车
telephone=电话声
tennis=网球声
thud=闷响
thunder and lightning=雷电声
tiger roar=虎啸声
time passing=时间流逝音效
title airy=轻盈气流标题音效
title buzz whoosh=带嗡鸣的掠过音效
title chime distortion=失真铃声标题音效
title crystal sweep=晶莹扫过音效
title digital whoosh=电子掠过音效
title distortion feedback=失真反馈标题音效
title feedback ascend=渐升反馈标题音效
title flange down=下沉镶边标题音效
title flange drone sweep=持续音镶边扫过音效
title flange feedback down=下沉镶边反馈音效
title flange sweep=镶边扫过音效
title laser hit=激光冲击标题音效
title metal hit=金属撞击标题音效
title metal slam=金属重撞标题音效
title metal sweep low=低沉金属扫过音效
title phase hit=移相撞击标题音效
title pulse ring=脉冲鸣响标题音效
title reverse feedback=倒放反馈标题音效
title sweep distortion=失真扫过音效
title sweep phase=移相扫过音效
title whip=甩鞭式标题音效
title whoosh flange=带镶边的掠过音效
title whoosh tone=带音调的掠过音效
toaster=吐司机
toilet flush=马桶冲水
toilet lid=马桶盖
town=小镇环境声
traffic=交通环境声
traffic city=城市交通环境声
traffic highway=公路交通环境声
train and crossing bell=火车与道口警铃
train at crossing=火车经过道口
train interior=火车车厢环境声
train pass=火车驶过
train station=火车站环境声
transformer hum=变压器嗡鸣
truck brake=卡车刹车
truck horn=卡车喇叭
truck pull away=卡车驶离
truck pull up=卡车驶近并停下
truck start stop=卡车启动和熄火
tumble down=翻滚落下
turbine=涡轮声
turnstile=旋转闸机
turntable needle drop=唱机落针
turntable needle skip=唱机跳针
turntable scratch=黑胶搓碟声
typewriter electric=电动打字机
typewriter manual=机械打字机
underwater=水下环境声
vacuum=吸尘器
velcro=魔术贴
vending machine=自动售货机
walrus roar=海象吼叫
washing machine=洗衣机
water bubbles=水中气泡声
water drip=滴水声
water fountain=喷泉水声
water lake=湖边水声
water ocean=海浪声
water ocean pier=码头海浪声
water river=河水声
water stream river=溪流与河水声
welder=焊接声
whale sounds=鲸鸣
what cartoon=卡通疑问声「什么？」
whistle=哨声
whoosh=呼啸掠过
wind=风声
wind haunted=阴森风声
window=窗户声
wolves howling=狼群嚎叫
wow cartoon=卡通惊叹声「哇！」
yeah cartoon=卡通欢呼「耶！」
zipper dress=裙子拉链
zipper jacket=外套拉链
zipper pants=裤子拉链
flutter feedback=颤动反馈音效
stab=刺击重音
flame thrower=喷火器火焰
scratch=刮擦声
football tackle=橄榄球擒抱撞击
fair=集市游园环境声
table=桌面碰撞声
wipe=擦拭划屏转场
zap=电击滋啦声
gas station air lift=加油站气动举升机
match=划火柴声
torch=火把燃烧声
dance hit fx=舞曲重击音效
drum dub fx=鼓点回声特效
""".strip()

APPLE_EXACT_TITLES: dict[str, str] = {}
for _line in _APPLE_ROWS.splitlines():
    if "=" in _line:
        _k, _v = _line.split("=", 1)
        APPLE_EXACT_TITLES[_k.strip().lower()] = _v.strip()

FOOTSTEP_ACTIONS: dict[str, str] = {
    "down": "下楼",
    "up": "上楼",
    "walk": "走路",
    "run": "跑步",
    "jog": "慢跑",
    "jump": "跳跃",
    "scuff": "擦地",
}

FOOTSTEP_SURFACES: dict[str, str] = {
    "bare": "赤脚",
    "hard concrete": "硬底鞋（水泥地）",
    "hard marble": "硬底鞋（大理石地面）",
    "hard wood": "硬底鞋（木地板）",
    "heels concrete": "高跟鞋（水泥地）",
    "heels marble": "高跟鞋（大理石地面）",
    "heels wood": "高跟鞋（木地板）",
    "mud": "泥地",
    "sneaker concrete": "运动鞋（水泥地）",
    "sneaker dirt": "运动鞋（土地）",
    "sneaker wood": "运动鞋（木地板）",
    "snow": "雪地",
}

# Multi-word commercial SFX phrases (longest matched first)
PHRASE_MAP: list[tuple[str, str]] = sorted(
    [
        ("sfx for transitions", "转场音效"),
        ("game sounds", "游戏音效"),
        ("nature sound", "自然音效"),
        ("sound effect", "音效"),
        ("sound fx", "音效"),
        ("bad signal", "信号故障"),
        ("no signal", "无信号"),
        ("voice assistant", "语音助手"),
        ("pixel displacement", "像素位移"),
        ("displacement map", "置换贴图"),
        ("rgb split", "RGB色散"),
        ("rgb shift", "RGB偏移"),
        ("rgb overlay", "RGB叠加"),
        ("flat transition", "扁平转场"),
        ("aggressive transition", "激进转场"),
        ("cinematic transition", "电影感转场"),
        ("simple transition", "极简转场"),
        ("cyber transition", "赛博转场"),
        ("glitch transition", "故障转场"),
        ("strobe transition", "频闪转场"),
        ("zoom transition", "缩放转场"),
        ("whip transition", "甩镜转场"),
        ("shake transition", "震动转场"),
        ("stretch transition", "拉伸转场"),
        ("spin transition", "旋转转场"),
        ("slide transition", "滑动转场"),
        ("pan transition", "横移转场"),
        ("light transition", "光效转场"),
        ("left right", "左到右"),
        ("right left", "右到左"),
        ("up down", "上到下"),
        ("down up", "下到上"),
        ("zoom in", "放大拉近"),
        ("zoom out", "缩小拉远"),
        ("slide in", "滑入"),
        ("slide out", "滑出"),
        ("fade in", "淡入"),
        ("fade out", "淡出"),
        ("pop in", "弹出入场"),
        ("pop out", "弹出退场"),
        ("pop up", "弹出"),
        ("power up", "充能启动"),
        ("power down", "断电关闭"),
        ("turn on", "开启"),
        ("turn off", "关闭"),
        ("sub drop", "低频下潜"),
        ("bass drop", "重低音下坠"),
        ("bass hit", "重低音撞击"),
        ("bass boom", "重低音轰鸣"),
        ("sci fi", "科幻"),
        ("8 bit", "8位像素"),
        ("8bit", "8位像素"),
        ("camera shutter", "相机快门"),
        ("camera click", "相机快门点击"),
        ("camera flash", "相机闪光灯"),
        ("mouse click", "鼠标点击"),
        ("button click", "按钮点击"),
        ("ui click", "界面点击"),
        ("key press", "按键声"),
        ("message notification", "消息提示音"),
        ("notifications and buttons", "提示与按键"),
        ("tv static", "电视雪花噪点"),
        ("tv noise", "电视噪点"),
        ("tv glitch", "电视故障"),
        ("tv off", "电视关机"),
        ("tv on", "电视开机"),
        ("vhs rewind", "VHS 倒带"),
        ("tape rewind", "磁带倒带"),
        ("tape stop", "磁带急停"),
        ("film burn", "胶片烧灼"),
        ("film projector", "电影放映机"),
        ("record scratch", "黑胶搓碟"),
        ("vinyl scratch", "黑胶搓碟"),
        ("vinyl crackle", "黑胶底噪"),
        ("white noise", "白噪音"),
        ("pink noise", "粉红噪音"),
        ("bubble pop", "气泡啵声"),
        ("water drop", "水滴声"),
        ("water splash", "水花溅起"),
        ("heart beat", "心跳声"),
        ("finger snap", "打响指"),
        ("hand clap", "拍手声"),
        ("page turn", "翻页声"),
        ("paper rip", "撕纸声"),
        ("paper crumple", "揉纸声"),
        ("pen click", "按圆珠笔"),
        ("glass break", "玻璃碎裂"),
        ("glass shatter", "玻璃粉碎"),
        ("car horn", "汽车鸣笛"),
        ("car pass", "汽车驶过"),
        ("door open", "开门声"),
        ("door close", "关门声"),
        ("door slam", "摔门声"),
        ("clock tick", "时钟滴答"),
        ("timer tick", "计时滴答"),
        ("coin collect", "获得金币"),
        ("level up", "升级提示"),
        ("game over", "游戏结束"),
        ("error alert", "错误提示"),
        ("success chime", "成功提示音"),
        ("notification bell", "提示铃声"),
        ("wind chime", "风铃声"),
        ("thunder clap", "惊雷声"),
        ("rain drops", "雨滴声"),
        ("fire crackle", "火焰噼啪声"),
        ("whoosh pass", "呼啸掠过"),
        ("fly by", "飞掠而过"),
        ("pass by", "疾驰掠过"),
        ("riser hit", "渐强撞击"),
        ("reverse hit", "倒放撞击"),
        ("reverse whoosh", "倒放呼啸"),
        ("reverse cymbal", "倒放镲片"),
        ("metal hit", "金属撞击"),
        ("metal clang", "金属铿锵"),
        ("wood hit", "木头敲击"),
        ("sword slash", "挥剑斩击"),
        ("laser beam", "激光束"),
        ("laser shot", "激光射击"),
        ("data stream", "数据流"),
        ("data processing", "数据处理"),
        ("computer bios", "电脑BIOS启动"),
        ("computer beep", "电脑蜂鸣"),
        ("screen damage", "屏幕损毁"),
        ("monitor glitch", "显示器故障"),
        ("satellite signal", "卫星信号"),
        ("analog distortion", "模拟失真"),
        ("only", "纯"),
    ],
    key=lambda kv: -len(kv[0]),
)

# Comprehensive single-word SFX dictionary (covers 100% of custom pack + broad commercial SFX terms)
WORD_MAP: dict[str, str] = {
    # Motion / Transition
    "transition": "转场",
    "transitions": "转场",
    "whoosh": "呼啸掠过",
    "whooshes": "呼啸掠过",
    "swoosh": "快速掠过",
    "swooshes": "快速掠过",
    "sweep": "扫过",
    "sweeps": "扫过",
    "swish": "嗖声掠过",
    "whip": "甩鞭",
    "riser": "渐强上升",
    "risers": "渐强上升",
    "rise": "上升",
    "rising": "渐升",
    "swell": "渐强澎湃",
    "zoom": "缩放",
    "spin": "旋转",
    "slide": "滑动",
    "slider": "滑块",
    "pan": "横移",
    "shuffle": "刷动",
    "cascade": "级联",
    "stretch": "拉伸",
    "stretching": "拉伸",
    "expansion": "扩张",
    "displacement": "位移",
    "offset": "偏移",
    "invert": "反转",
    "reverse": "倒放",
    "rewind": "倒带",
    "forward": "快进",
    "flyby": "飞掠",
    "pass": "掠过",
    "motion": "动效",
    "motions": "动效",
    "movement": "动态",
    "appear": "出现",
    "disappear": "消失",
    "intro": "开场",
    "outro": "结尾",
    "ending": "结尾",
    "open": "打开",
    "opening": "开启",
    "close": "关闭",
    "closing": "闭合",
    "in": "入场",
    "out": "退场",
    "up": "向上",
    "down": "向下",
    "left": "向左",
    "right": "向右",
    "cross": "交叉",
    "angle": "角度",
    "linear": "线性",
    "straight": "直线",
    # Impact / Bass / Percussion
    "impact": "撞击",
    "impacts": "撞击",
    "hit": "重击",
    "hits": "重击",
    "punch": "拳击重打",
    "slam": "猛撞",
    "smash": "砸碎",
    "crash": "碰撞",
    "crashes": "碰撞",
    "boom": "轰鸣",
    "explosion": "爆炸",
    "explosions": "爆炸",
    "blast": "冲击爆破",
    "thud": "闷响",
    "thump": "低沉撞击",
    "drop": "下坠",
    "subdrop": "低频下潜",
    "sub": "超低音",
    "bass": "低音",
    "braam": "史诗号角",
    "stomp": "重踏",
    "stomps": "重踏",
    "percussion": "打击乐",
    "drum": "鼓声",
    "drums": "鼓点",
    "kick": "底鼓",
    "snare": "军鼓",
    "clap": "拍手",
    "snap": "响指",
    "cymbal": "镲片",
    "trill": "颤音",
    "shake": "震动",
    "rumble": "轰隆低鸣",
    "pulse": "脉冲",
    "beat": "节拍",
    # UI / Tech / Glitch / Cyber
    "click": "点击",
    "clicks": "点击",
    "button": "按钮",
    "buttons": "按键",
    "ui": "界面",
    "interface": "交互界面",
    "menu": "菜单",
    "switch": "开关",
    "toggle": "切换开关",
    "tap": "轻触",
    "tick": "滴答",
    "beep": "蜂鸣提示",
    "ping": "叮咚提示",
    "ding": "叮声",
    "bell": "铃声",
    "chime": "风铃提示",
    "chimes": "铃音",
    "alert": "提醒",
    "alarm": "警报",
    "notification": "提示音",
    "notifications": "提示音",
    "message": "消息",
    "confirmation": "确认成功",
    "confirm": "确认",
    "success": "成功",
    "failure": "失败",
    "fail": "失败",
    "error": "错误",
    "warning": "警告",
    "payment": "支付成功",
    "glitch": "故障",
    "glitches": "故障",
    "cyber": "赛博",
    "scifi": "科幻",
    "tech": "科技",
    "digital": "电子",
    "electronic": "电子",
    "electro": "电音",
    "electric": "电流",
    "electricity": "电流",
    "static": "静电噪点",
    "noise": "噪点",
    "distortion": "失真",
    "strobe": "频闪",
    "flicker": "闪烁",
    "sparkle": "闪耀",
    "spark": "火花",
    "laser": "激光",
    "beam": "光束",
    "scan": "扫描",
    "scanner": "扫描仪",
    "radar": "雷达",
    "sonar": "声呐",
    "signal": "信号",
    "satellite": "卫星",
    "radio": "无线电",
    "tv": "电视",
    "vhs": "VHS录像带",
    "analog": "模拟复古",
    "retro": "复古",
    "vintage": "复古",
    "tape": "磁带",
    "film": "胶片",
    "cinema": "电影",
    "cinematic": "电影感",
    "epic": "史诗",
    "trailer": "预告片",
    "data": "数据",
    "computer": "电脑",
    "bios": "BIOS系统",
    "monitor": "显示器",
    "screen": "屏幕",
    "keyboard": "键盘",
    "typing": "打字",
    "mouse": "鼠标",
    "phone": "手机",
    "camera": "相机",
    "shutter": "快门",
    "flash": "闪光",
    "pixel": "像素",
    "pixels": "像素",
    "pixelation": "像素化",
    "grid": "网格",
    "cells": "晶格",
    "blocks": "方块",
    "tile": "平铺",
    "strips": "条纹",
    "map": "贴图",
    "composite": "复合",
    "overlay": "叠加",
    "particles": "粒子",
    "rgb": "RGB",
    "damage": "损毁",
    "broken": "破碎",
    "corrupt": "损坏",
    "bad": "异常",
    "robot": "机器人",
    "servo": "伺服机械",
    "mechanic": "机械",
    "mechanical": "机械",
    "machine": "机器",
    "gear": "齿轮",
    "engine": "引擎",
    "motor": "电机",
    "synth": "合成器",
    "tonal": "音调",
    "tone": "音调",
    "chord": "和弦",
    "drone": "持续氛围",
    "pad": "氛围铺底",
    # Style / Mood / Adjectives
    "aggressive": "激进",
    "heavy": "沉重",
    "massive": "震撼宏大",
    "big": "宏大",
    "large": "大型",
    "huge": "巨大",
    "deep": "深沉",
    "low": "低沉",
    "high": "高频",
    "hard": "强烈",
    "soft": "轻柔",
    "light": "轻盈",
    "gentle": "柔和",
    "calm": "平静",
    "smooth": "顺滑",
    "clean": "干净",
    "crisp": "清脆",
    "sharp": "锐利",
    "bright": "明亮",
    "dark": "暗黑",
    "scary": "恐怖",
    "horror": "惊悚",
    "eerie": "诡异",
    "tension": "紧张",
    "suspense": "悬疑",
    "mystery": "神秘",
    "magic": "魔法",
    "magical": "奇幻魔法",
    "airy": "空气感",
    "wide": "宽广",
    "short": "短版",
    "long": "长版",
    "fast": "快速",
    "quick": "迅捷",
    "slow": "缓慢",
    "flat": "扁平",
    "simple": "极简",
    "minimal": "极简",
    "corporate": "商务",
    "business": "商务",
    "modern": "现代",
    "futuristic": "未来感",
    "design": "设计感",
    "random": "随机",
    "roughly": "粗犷",
    "rough": "粗糙",
    "turbulent": "湍流",
    "abruptly": "突兀急停",
    "least": "极轻",
    "min": "轻度",
    "med": "中度",
    "medium": "中度",
    "max": "强力",
    "small": "小型",
    "tiny": "微弱",
    "single": "单次",
    "double": "双击",
    "multi": "多重",
    "loop": "循环",
    "one": "单段",
    # Nature / Liquids / Materials / Cartoon / Game / People
    "bubble": "气泡",
    "bubbles": "气泡",
    "pop": "啵声弹出",
    "pops": "啵声弹出",
    "liquid": "液体",
    "water": "水声",
    "splash": "溅水",
    "drip": "滴水",
    "pour": "倒水",
    "rain": "雨声",
    "wind": "风声",
    "thunder": "雷声",
    "fire": "火焰",
    "ocean": "海浪",
    "wave": "波浪",
    "river": "河流",
    "forest": "森林",
    "nature": "自然",
    "ambient": "环境氛围",
    "ambience": "环境氛围",
    "atmosphere": "空间氛围",
    "room": "室内空间",
    "wood": "木质",
    "wooden": "木质",
    "glass": "玻璃",
    "metal": "金属",
    "metallic": "金属质感",
    "stone": "石块",
    "rock": "摇滚",
    "paper": "纸张",
    "plastic": "塑料",
    "cloth": "布料",
    "leather": "皮革",
    "cartoon": "卡通",
    "comic": "喜剧",
    "comedy": "搞笑",
    "funny": "趣味",
    "boing": "弹簧弹跳",
    "game": "游戏",
    "arcade": "街机",
    "coin": "金币",
    "jump": "跳跃",
    "score": "得分",
    "bonus": "奖励",
    "human": "人声",
    "voice": "语音",
    "vocal": "人声",
    "assistant": "助手",
    "crowd": "人群",
    "applause": "掌声",
    "cheer": "欢呼",
    "laugh": "笑声",
    "laughter": "笑声",
    "breath": "呼吸",
    "gasp": "倒吸气",
    "cough": "咳嗽",
    "sneeze": "打喷嚏",
    "whisper": "低语",
    "scream": "尖叫",
    "footstep": "脚步声",
    "footsteps": "脚步声",
    "door": "门声",
    "knock": "敲门",
    "clock": "时钟",
    "timer": "计时器",
    "gun": "枪声",
    "shot": "射击",
    "sword": "剑声",
    "knife": "刀具",
    "car": "汽车",
    "truck": "卡车",
    "train": "火车",
    "airplane": "飞机",
    "plane": "飞机",
    "jet": "喷气机",
    "helicopter": "直升机",
    "siren": "警笛",
    "horn": "喇叭",
    "bird": "鸟鸣",
    "birds": "鸟鸣",
    "dog": "狗叫",
    "cat": "猫叫",
    "horse": "马声",
    "lion": "狮吼",
    "wolf": "狼嚎",
    "foley": "动作拟音",
    "animals": "动物",
    "people": "人物",
    "weapons": "武器",
    "transportation": "交通运输",
    "sports": "运动",
    "leisure": "休闲",
    "work": "工作",
    "home": "生活",
    "misc": "其他",
    # Glue / Misc
    "sound": "音效",
    "sounds": "音效",
    "sfx": "音效",
    "fx": "音效",
    "audio": "音频",
    "and": "与",
    "with": "带",
    "for": "",
    "the": "",
    "of": "",
    "to": "至",
    "on": "",
    "at": "",
    "by": "",
    "x": "×",
}

FOLDER_EXACT_MAP: dict[str, str] = {
    "ambience": "环境氛围",
    "animals": "动物",
    "explosions": "爆炸",
    "foley": "动作拟音",
    "impacts & crashes": "撞击碰撞",
    "mech:tech": "机械科技",
    "misc.": "其他",
    "motions & transitions": "动效转场",
    "people": "人物",
    "sci-fi": "科幻",
    "sports & leisure": "运动休闲",
    "transportation": "交通运输",
    "weapons": "武器",
    "work:home": "工作生活",
}


def has_chinese(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def _normalize_apple_key(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _footstep_title(series: str) -> str | None:
    prefix = "footsteps "
    if not series.startswith(prefix):
        return None
    details = series[len(prefix):]
    if " " not in details:
        return None
    surface, action_key = details.rsplit(" ", 1)
    action = FOOTSTEP_ACTIONS.get(action_key)
    surf_cn = FOOTSTEP_SURFACES.get(surface)
    if action and surf_cn:
        return f"{action}脚步声 · {surf_cn}"
    return None


def _apple_lookup(stem: str) -> str | None:
    norm = _normalize_apple_key(stem)
    if not norm:
        return None
    if norm in APPLE_EXACT_TITLES:
        return APPLE_EXACT_TITLES[norm]
    parts = norm.split(" ")
    variants: list[str] = []
    while len(parts) > 1 and parts[-1].isdigit():
        variants.append(parts.pop())
    series = " ".join(parts)
    base = APPLE_EXACT_TITLES.get(series) or _footstep_title(series)
    if base:
        if variants:
            return f"{base} {' '.join(reversed(variants))}"
        return base
    return None


def _translate_english_fragment(fragment: str) -> tuple[str, bool]:
    """Translate an English SFX fragment (without parentheses) into natural Chinese."""
    raw = (fragment or "").strip()
    if not raw or has_chinese(raw):
        return raw, False

    # First try Apple curated dictionary on this fragment
    apple_hit = _apple_lookup(raw)
    if apple_hit:
        return apple_hit, True

    # Tokenize into words/numbers while preserving camelCase splits (e.g. SubDrop -> Sub Drop)
    split_camel = re.sub(r"([a-z])([A-Z])", r"\1 \2", raw)
    # Also split letters attached to numbers (e.g. Whoosh01 -> Whoosh 01, 20x -> 20 x)
    split_nums = re.sub(r"([a-zA-Z])(\d)", r"\1 \2", split_camel)
    split_nums = re.sub(r"(\d)([a-zA-Z])", r"\1 \2", split_nums)
    tokens = re.findall(r"[a-zA-Z0-9]+", split_nums.lower())
    if not tokens:
        return raw, False

    out_parts: list[str] = []
    translated_any = False
    i = 0
    n = len(tokens)

    while i < n:
        # Longest-first multi-word phrase lookup (up to 4 tokens)
        matched_phrase = None
        matched_len = 0
        max_win = min(4, n - i)
        for win in range(max_win, 1, -1):
            cand = " ".join(tokens[i : i + win])
            for pk, pv in PHRASE_MAP:
                if cand == pk:
                    matched_phrase = pv
                    matched_len = win
                    break
            if matched_phrase is not None:
                break

        if matched_phrase is not None:
            if matched_phrase:
                out_parts.append(matched_phrase)
            translated_any = True
            i += matched_len
            continue

        tok = tokens[i]
        if tok.isdigit():
            out_parts.append(tok)
        elif tok in WORD_MAP:
            cn = WORD_MAP[tok]
            if cn:
                out_parts.append(cn)
            translated_any = True
        else:
            # Try singular stem (-s / -es / -ing / -ed)
            singular = None
            for suf in ("ies", "es", "s", "ing", "ed"):
                if len(tok) > len(suf) + 2 and tok.endswith(suf):
                    cand = (tok[:-3] + "y") if suf == "ies" else tok[: -len(suf)]
                    if cand in WORD_MAP:
                        singular = WORD_MAP[cand]
                        break
            if singular:
                out_parts.append(singular)
                translated_any = True
            else:
                out_parts.append(tok.upper() if len(tok) <= 3 else tok.capitalize())
        i += 1

    if not translated_any:
        return raw, False

    # Assemble cleanly: join adjacent Chinese words without spaces, keep a space before numbers
    cleaned: list[str] = []
    for part in out_parts:
        if not part:
            continue
        # Avoid duplicate consecutive terms (e.g. 转场 + 转场, 音效 + 音效)
        if cleaned and (cleaned[-1] == part or (part == "音效" and cleaned[-1].endswith("音效"))):
            continue
        cleaned.append(part)

    result = ""
    for part in cleaned:
        if not result:
            result = part
        elif part.isdigit() or result[-1].isdigit() or (part.isascii() and result[-1].isascii()):
            result += " " + part
        else:
            result += part

    result = re.sub(r"\s+", " ", result).strip()
    return (result or raw), True


def translate_sound_name(stem: str) -> tuple[str, bool]:
    """Translate an English SFX stem to Chinese. Leaves already-Chinese names untouched.

    Returns (display_title, was_translated).
    """
    raw = (stem or "").strip()
    if not raw or has_chinese(raw):
        return raw, False

    # Direct Apple curated lookup first
    direct = _apple_lookup(raw)
    if direct:
        return direct, True

    # Handle trailing or embedded parenthetical qualifiers: e.g. 'Whoosh 21 (right-left, airy)'
    paren_match = re.match(r"^(.*?)\s*\(([^()]+)\)\s*(.*)$", raw)
    if paren_match:
        head_raw, inside_raw, tail_raw = paren_match.groups()
        head_cn, head_tr = _translate_english_fragment(head_raw) if head_raw.strip() else ("", False)
        tail_cn, tail_tr = _translate_english_fragment(tail_raw) if tail_raw.strip() else ("", False)

        # Comma-separated qualifiers inside parentheses
        sub_quals = [q.strip() for q in re.split(r"[,;/]+", inside_raw) if q.strip()]
        translated_quals: list[str] = []
        qual_tr = False
        for q in sub_quals:
            q_cn, q_ok = _translate_english_fragment(q)
            translated_quals.append(q_cn)
            qual_tr = qual_tr or q_ok

        if head_tr or qual_tr or tail_tr:
            qual_str = f"（{'、'.join(translated_quals)}）" if translated_quals else ""
            combined = f"{head_cn}{qual_str}"
            if tail_cn:
                combined = f"{combined} {tail_cn}".strip()
            return combined.strip(), True
        return raw, False

    return _translate_english_fragment(raw)


def translate_folder_label(folder_name: str) -> str:
    """Return bilingual folder label for English folders; keep Chinese folders untouched."""
    raw = (folder_name or "").strip()
    if not raw or has_chinese(raw):
        return raw
    low = raw.lower()
    if low in FOLDER_EXACT_MAP:
        return f"{raw} · {FOLDER_EXACT_MAP[low]}"
    # Strip numeric prefix like '04. CLICKS' -> translate 'CLICKS'
    m = re.match(r"^(\d+[\.\-_\s]+)(.+)$", raw)
    core = m.group(2).strip() if m else raw
    cn, ok = translate_sound_name(core)
    if ok and has_chinese(cn):
        return f"{raw} · {cn}"
    return raw
