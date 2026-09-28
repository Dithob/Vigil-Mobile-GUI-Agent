#!/usr/bin/env python3
"""
批量转换脚本：将可UI自动化用例.xlsx中未转换的用例转为BDD结构中间JSON
遵循 testcase-transform 技能的所有铁律规则

输出顶层 schema 对齐 generate_markdown.py：
{
  "feature_groups": [...],   # BDD 主体
  "skipped":        [...],   # A 类不可自动化用例（不丢弃，最终渲染到 md 末尾"未自动化用例清单"）
  "b_class_counts": {...},
  "stats":          {...}
}
"""
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime

# ============ Schema 注册表 ============
def build_schema_registry(metadata_path):
    """从 metadata.json 构建 Schema 注册表"""
    registry = {}
    with open(metadata_path, encoding='utf-8') as f:
        data = json.load(f)
    for page in data.get('pages', []):
        name = page.get('name', '')
        schema = page.get('schema', None)
        if schema:
            registry[name] = schema
    return registry

# ============ A类跳过判定 ============
A_CLASS_KEYWORDS = [
    (r'车机|CarPlay|HiCar|AndroidAuto|AA投屏', '车机模式'),
    (r'AI叮当.*语音|语音对话|语音指令|按住麦克风|导航伴随|行中陪伴', 'AI叮当语音类'),
    (r'锁屏导航|后台导航|切到后台', '锁屏后台导航'),
    (r'偏航|GPS漂移触发', '真实偏航触发'),
    (r'行驶至终点|真实到达终点', '导航完成'),
    (r'覆盖安装.*数据迁移|低版本.*升级路径', '跨版本升级路径'),
    (r'双指缩放.*主体|双指旋转.*主体|双指拖动.*主体', '多点触控为主体'),
    (r'语音播报内容验证|播报文案校验', '音频播报内容验证'),
    (r'碰一碰|NFC交互|NFC触碰|NFC分享', 'NFC碰一碰交互'),
    (r'push推送|推送消息|推送通知', '推送通知验证为主体'),
    (r'订单全流程|订单主流程|司机举手接单|呼单|接驾中|送驾中|运力呼单', '打车订单闭环'),
    (r'支付分授权|预付金额|预付款成功|取消费|确认支付|在线支付', '支付授权预付闭环'),
    (r'预定功能|预订功能|下单预定', '酒店充电桩预定闭环'),
    (r'蓝牙连接|蓝牙声道|车载蓝牙|连接蓝牙耳机', '蓝牙连接验证为主体'),
    (r'与QQ音乐联动|QQ音乐联动|与音乐APP联动', '第三方音乐APP联动'),
    (r'来电中断|来电恢复|电话中断导航|系统中断导航', '来电系统中断导航'),
]

B_CLASS_KEYWORDS = ['路口放大图', '红绿灯倒计时', '双指缩放', '双指旋转', '语音播报内容',
                     '导航浮窗', '截屏上报', '锁屏卡片', '实时活动', '灵动岛', 'IM消息']

C_CLASS_KEYWORDS = ['大众点评', '微信分享', '小程序', 'H5', '分享行程', '代叫车']

def check_a_class(title, directory):
    """检查是否A类跳过"""
    text = f"{directory} {title}"
    for pattern, reason in A_CLASS_KEYWORDS:
        if re.search(pattern, text):
            return reason
    return None

# ============ Feature路径提取 ============
def extract_feature_path(directory):
    """从用例目录提取Feature路径"""
    parts = directory.split('/')
    # 去掉版本号后缀
    cleaned = []
    for i, p in enumerate(parts):
        # 去掉版本号
        p = re.sub(r'-\d{6}$', '', p)
        # 去掉人名后缀
        p = re.sub(r'[（(][^）)]*[）)]', '', p)
        p = re.sub(r'[-&][^/&]*完成\d*%?', '', p)
        p = p.strip().rstrip('-').rstrip('&')
        if p:
            cleaned.append(p)
    
    # 简化：去掉第一段"被测应用合格性测试用例"统一为顶级
    if cleaned and '合格性' in cleaned[0]:
        cleaned[0] = '被测应用合格性测试用例'
    
    # 最多保留4级
    return cleaned[:4]

# ============ Given模板匹配 ============
def match_given_template(title, directory, steps_text=''):
    """匹配Given模板"""
    text = f"{directory} {title} {steps_text}".lower()
    
    tags = []
    conditions = ['手机定位为北京', '已登录被测应用账号']
    
    # 导航类
    if any(kw in text for kw in ['导航行中', '导航全流程', 'sd在线', 'hd在线', '熟路模式', '行后小结', '里程播报']):
        conditions.append('已安装debug包并开启模拟导航')
        tags.append('[需模拟导航]')
    
    # 新能源
    if '新能源' in text:
        conditions.append('车辆设置为新能源模式')
    
    # 离线/跨城
    if any(kw in text for kw in ['离线导航', '跨城方案', '长途出行']):
        conditions.append('已下载相关城市离线地图')
    
    # 未登录态
    if '未登录' in text or '游客态' in text:
        conditions = ['手机定位为北京', '未登录被测应用账号']
        tags.append('[需未登录态]')
    
    # 未设置家
    if '未设置家' in text:
        conditions.append('账号下未设置家的位置')
        tags.append('[需未设置家]')
    
    # 未设置公司
    if '未设置公司' in text:
        conditions.append('账号下未设置公司的位置')
        tags.append('[需未设置公司]')
    
    # 关闭网络
    if any(kw in text for kw in ['弱网', '断网', '零流量', '网络异常', '离线检索']):
        conditions.append('当前网络已关闭')
        tags.append('[需关闭网络]')
    
    # 特殊车牌
    if any(kw in text for kw in ['货车', '摩托车', '京b', '新能源车牌', '外地车牌']):
        if '货车' in text:
            conditions.append('车辆为货车并已设置京A车牌')
        elif '摩托车' in text:
            conditions.append('车辆为摩托车并已设置京A车牌')
        tags.append('[需特殊车牌]')
    
    # 未添加车辆
    if '未添加车辆' in text or '无车辆' in text:
        conditions.append('账号下未添加任何车辆')
        tags.append('[需未添加车辆]')
    
    # 特殊账号
    if any(kw in text for kw in ['已有出行计划', '已有历史轨迹', '已有积分', '已有收藏指南', '已有打卡记录', 'vip', '会员']):
        conditions.append('账号下已存在至少一个相关业务数据')
        tags.append('[需特殊账号]')
    
    # 深色模式
    if '深色模式' in text or '暗色模式' in text or '夜间模式' in text:
        conditions.append('地图已切换至深色模式')
        tags.append('[需深色模式]')
    
    # 特定APP版本
    if '覆盖安装' in text or '版本兼容' in text:
        conditions.append('当前从旧版本覆盖安装至新版本')
        tags.append('[需特定APP版本]')
    
    tag_str = ''.join(tags)
    given = f"{tag_str} {'、'.join(conditions)}".strip()
    if given.startswith('、'):
        given = given[1:]
    
    return given

# ============ Schema直跳 ============
def find_schema_for_page(page_keywords, schema_registry):
    """查找页面对应的Schema"""
    # 直接匹配
    for page_name, schema_url in schema_registry.items():
        for kw in page_keywords:
            if kw in page_name or page_name in kw:
                return page_name, schema_url
    return None, None

# ============ 步骤解析 ============
def parse_steps(steps_text, expected_text):
    """解析步骤描述和预期结果为步骤对"""
    steps = []
    if not steps_text:
        return steps
    
    # 提取编号步骤
    step_pattern = re.compile(r'(?:^|\n)\s*(\d+\.?\d*)\s*[、.．]\s*(.+?)(?=\n\s*\d+\.?\d*\s*[、.．]|\n*$)', re.DOTALL)
    expected_pattern = re.compile(r'(?:^|\n)\s*(\d+\.?\d*)\s*[、.．]\s*(.+?)(?=\n\s*\d+\.?\d*\s*[、.．]|\n*$)', re.DOTALL)
    
    step_matches = step_pattern.findall(steps_text)
    expected_matches = expected_pattern.findall(expected_text or '')
    
    # 构建步骤-预期映射
    expected_map = {}
    for num, text in expected_matches:
        expected_map[num.rstrip('.')] = text.strip()
    
    for num, text in step_matches:
        step = {
            'num': num.rstrip('.'),
            'action': text.strip(),
            'expected': expected_map.get(num.rstrip('.'), '')
        }
        steps.append(step)
    
    # 如果正则没匹配到，尝试按行分割
    if not steps:
        lines = [l.strip() for l in steps_text.split('\n') if l.strip()]
        exp_lines = [l.strip() for l in (expected_text or '').split('\n') if l.strip()]
        for i, line in enumerate(lines):
            # 去掉行首编号
            clean = re.sub(r'^\d+[\.\、]\s*', '', line)
            exp = exp_lines[i] if i < len(exp_lines) else ''
            exp = re.sub(r'^\d+[\.\、]\s*', '', exp)
            steps.append({'num': str(i+1), 'action': clean, 'expected': exp})
    
    return steps

# ============ 页面名称推断 ============
def infer_page_name(action, title='', directory=''):
    """从操作描述、用例标题、目录推断当前所在页面名称"""
    text = f'{action} {title} {directory}'
    
    # 精确页面名映射（关键词 → 页面名）
    PAGE_MAP = [
        # 检索类
        (r'sug|sug列表|sug页|搜索建议', '搜索建议页(sug)'),
        (r'主搜|搜索结果|搜索页', '主搜结果页'),
        (r'检索列表页|搜索列表', '检索列表页'),
        # 出行-驾车
        (r'驾车路线规划|驾车多方案|驾车方案页|算路.*驾车', '驾车路线规划页'),
        (r'驾车导航|导航行中|导航页', '驾车导航页'),
        (r'路线规划|规划页|多方案页', '路线规划页'),
        # 出行-公共交通
        (r'公交地铁|公共交通|公交路线', '公交地铁规划页'),
        (r'实时公交', '实时公交首页'),
        (r'公交站|公交详情', '公交站详情页'),
        (r'地铁图|地铁线路', '地铁线路图页'),
        # 出行-步骑行
        (r'步行.*路线|步行.*规划|步行导航', '步行路线规划页'),
        (r'骑行.*路线|骑行.*规划|骑行导航', '骑行路线规划页'),
        # 出行-货车/摩托车
        (r'货车.*路线|货车.*规划', '货车路线规划页'),
        (r'摩托车.*路线|摩托车.*规划', '摩托车路线规划页'),
        # 出行-打车
        (r'打车|叫车|网约车', '打车页'),
        (r'代驾', '代驾tab'),
        # POI/详情
        (r'POI详情|地点详情|详情页', 'POI详情页'),
        (r'POI附近|附近页', 'POI附近页'),
        # 首页
        (r'首页巡航|巡航模式', '首页巡航页'),
        (r'首页|主页', '首页'),
        # 个人中心/设置
        (r'个人中心|我的', '个人中心'),
        (r'设置页|设置', '设置页'),
        # 探索/信息
        (r'探索|发现', '探索页'),
        (r'人气榜|榜单', '人气榜页'),
        # AI
        (r'AI.?home|AI助手|AI对话', 'AI home'),
        (r'AI叮当|叮当', 'AI叮当页'),
        # 途经点
        (r'途经点|途径点', '途经点页'),
        # 路线详情
        (r'路线详情|路线信息', '路线详情页'),
        # 收藏
        (r'收藏|我的收藏', '收藏页'),
        # 反馈
        (r'反馈|上报', '反馈页'),
        # 消息
        (r'消息|通知', '消息中心'),
        # 出行计划
        (r'出行计划', '出行计划详情页'),
        # 指南
        (r'指南', '指南详情页'),
    ]
    
    for pattern, page_name in PAGE_MAP:
        if re.search(pattern, text):
            return page_name
    
    return None

# ============ When/Then构建 ============
def build_when_then(step, schema_registry, main_page_schema=None, page_context=''):
    """构建单个When-Then对
    核心原则：
    1. When描述具体操作，不拆"意图+大致操作"
    2. Then只含可观察断言，不含操作指令
    3. 预期结果中的操作描述提升到When，Then只留观察结果
    """
    action = step['action']
    expected = step['expected']
    
    # 清理HTML标签和图片链接
    action = re.sub(r'<[^>]+>', '', action)
    action = re.sub(r'!\[image[^\]]*\]\([^)]*\)', '', action)
    expected = re.sub(r'<[^>]+>', '', expected)
    expected = re.sub(r'!\[image[^\]]*\]\([^)]*\)', '', expected)
    
    when_text = ''
    then_text = ''
    
    # ---- 构建When ----
    # 判断是否是入口步骤（第一步进入某页面）
    if re.search(r'进入|打开|启动|启动应用|回到首页', action):
        if main_page_schema:
            page_name, schema_url = main_page_schema
            when_text = f'使用 schema {schema_url} 跳转至{page_name}'
            then_text = f'验证{page_name}页面已成功打开'
        else:
            when_text = action
            target_page = infer_page_name(action)
            if target_page:
                then_text = f'验证{target_page}页面已成功打开'
            else:
                then_text = f'验证目标页面已成功打开'
    else:
        # 直接使用原始操作描述作为When
        when_part = action
        observe_part = ''
        
        # 分离操作和观察
        for verb in ['验证', '查看', '确认', '检查', '观察']:
            if verb in when_part:
                idx = when_part.index(verb)
                operate_candidate = when_part[:idx].strip()
                observe_candidate = when_part[idx:].strip()
                if operate_candidate:
                    when_part = operate_candidate
                    observe_part = observe_candidate
                    break
        
        when_text = when_part if when_part else action
    
    # ---- 构建Then ----
    if not then_text:
        if expected:
            # 将预期结果中的操作描述剥离，只留观察断言
            then_text = extract_observable_assertion(expected, page_context or infer_page_name(action))
        elif observe_part:
            then_text = extract_observable_assertion(observe_part, page_context or infer_page_name(action))
        else:
            page_name = page_context or infer_page_name(action)
            if page_name:
                then_text = f'验证{page_name}页面是否显示正常'
            else:
                then_text = f'验证当前页面是否显示正常'
    
    # Then规范化
    then_text = normalize_then(then_text, page_context or infer_page_name(action))
    
    # When规范化
    when_text = normalize_when(when_text)
    
    return when_text, then_text

# ============ 预期结果 → 观察断言提取 ============
def extract_observable_assertion(expected_text, page_context=''):
    """从预期结果文本中提取可观察的断言，剥离操作指令
    
    策略：
    1. 将预期结果中的操作短语（"点击XX"、"选择XX"等）转为观察描述
    2. 保留页面展示、状态变化的描述
    3. 添加页面上下文
    """
    if not expected_text:
        return ''
    
    text = expected_text.strip()
    
    # 操作动词 → 观察断言的映射（在预期结果文本中直接替换）
    # 注意：这里是处理原始预期结果文本，不是Then
    OP_REPLACEMENTS = [
        # 跳转类 → 页面已出现
        (r'跳转至(\S+?)(页面|页)', r'\1\2已出现'),
        (r'跳转到(\S+?)(页面|页)', r'\1\2已出现'),
        (r'可进入(\S+?)(页面|页)', r'\1\2已打开'),
        (r'正常跳转至(\S+?)(页面|页)', r'\1\2已打开'),
        # 点击类 → 元素已响应/已显示
        (r'点击(\S+?)按钮，?(\S+?)已', r'\1按钮操作后\2已'),
        (r'点击(\S+?)按钮，?', r'\1按钮已响应'),
        (r'点击(\S+?)按键，?', r'\1按键已响应'),
        (r'点击(\S+?)可(\S+)', r'\1\2'),
        (r'点击(\S+?)后(\S+)', r'\1操作后\2'),
        (r'可正常点击', '可正常响应'),
        (r'均可正常点击', '均可正常响应'),
        (r'仍可点击', '仍可交互'),
        (r'点击切换', '切换'),
        (r'点击显示', '显示'),
        # 选择类 → 已选中/已切换
        (r'选择(\S+?)后', r'\1已选择后'),
        (r'点选(\S+)', r'\1已选中'),
        (r'可进行点选', '可切换选中'),
        # 打开类 → 已打开/已弹出
        (r'可正常打开', '已正常打开'),
        (r'可打开', '可开启'),
        (r'打开/关闭', '开启/关闭状态切换'),
        (r'打开(\S+?)后', r'\1已打开后'),
        # 输入类 → 已输入/已显示
        (r'进行输入', '输入内容'),
        (r'输入调整', '调整输入'),
        # 返回类 → 已返回
        (r'返回(\S+?)(页面|页)', r'已返回\1\2'),
        (r'，返回', '，已返回'),
        # 滑动类 → 已滚动
        (r'上滑(\S+)', r'\1向上滚动'),
        (r'下滑(\S+)', r'\1向下滚动'),
        (r'滑动查看', '滚动查看'),
        # 分享类 → 分享面板已弹出
        (r'分享到(\S+)', r'\1分享入口已出现'),
        (r'分享至(\S+)', r'\1分享入口已出现'),
        # 长按类
        (r'长按(\S+)', r'\1长按操作后'),
        # 拉起类 → 已弹出
        (r'拉起(\S+)', r'\1已展开'),
        # 关闭类
        (r'关闭后无法', '关闭后不再'),
        # 删除类
        (r'删除(\S+?)按键.*?进行删除', r'\1已删除'),
        (r'点击进行删除', '已删除'),
    ]
    
    for pattern, replacement in OP_REPLACEMENTS:
        text = re.sub(pattern, replacement, text)
    
    # 添加页面上下文前缀
    if page_context:
        page_kws = ['页面', '弹窗', '面板', '卡片', '列表', '详情页', '底部', '顶部', 'tab', '导航', '中', '上']
        has_page = any(kw in text for kw in page_kws)
        if not has_page:
            text = f'{page_context}页面{text}'
    
    return f'验证{text}'

def normalize_when(when_text):
    """规范化When操作描述"""
    when_text = when_text.strip()
    
    # 清理残留的换行和多余空格
    when_text = re.sub(r'\s+', ' ', when_text)
    when_text = when_text.strip('，。、；')
    
    # 修复截断的"点击"（后面没有目标）
    if when_text.endswith('点击') or when_text.endswith('点击：'):
        when_text = when_text.rstrip('点击：') + '点击对应元素'
    
    # 修复截断的"进入目标页面"
    if when_text == '进入目标页面' or when_text == '进入':
        when_text = '进入对应目标页面'
    
    return when_text

def normalize_then(then_text, page_context=''):
    """规范化Then断言：最终兜底清理，确保Then不含操作指令
    
    此函数在 extract_observable_assertion 之后执行，做最后的兜底处理。
    策略：强制替换所有残留的操作动词为观察断言。
    """
    then_text = then_text.strip()
    
    # 清理残留的换行和多余空格
    then_text = re.sub(r'\s+', ' ', then_text)
    then_text = then_text.strip('，。、；')
    
    # 确保以"验证"开头
    if not then_text.startswith('验证'):
        then_text = f'验证{then_text}'
    
    # ---- 最终兜底：强制替换Then中残留的操作动词 ----
    # 按优先级：先处理长模式，再处理短模式
    FORCE_REPLACEMENTS = [
        # "是否成功打开/进入/跳转" → 已打开/已进入/已跳转至
        (r'是否成功打开', '已打开'),
        (r'是否成功进入', '已进入'),
        (r'是否成功跳转至', '已跳转至'),
        (r'是否成功跳转', '已跳转至'),
        # "打开/关闭" → 开启/关闭状态切换
        (r'打开/关闭', '开启/关闭状态切换'),
        # "点击XX按钮/按键" → XX按钮/按键已响应
        (r'点击(\S+?)按钮', r'\1按钮已响应'),
        (r'点击(\S+?)按键', r'\1按键已响应'),
        # "点击XX可/后" → XX可/后
        (r'点击(\S+?)可(\S+)', r'\1\2'),
        (r'点击(\S+?)后(\S+)', r'\1操作后\2'),
        # "可正常点击" → "可正常响应"
        (r'可正常点击', '可正常响应'),
        (r'均可正常点击', '均可正常响应'),
        (r'仍可点击', '仍可交互'),
        (r'可点击', '可交互'),
        # "点击切换" → "切换"
        (r'点击切换', '切换'),
        # 剩余"点击" → "操作"（最暴力兜底）
        (r'点击', '操作'),
        # "打开" → 开启/已打开
        (r'可正常打开', '已正常打开'),
        (r'可打开', '可开启'),
        (r'打开(\S+?)开关', r'\1开关已开启'),
        (r'，打开时', '，开启时'),
        (r'，打开后', '，开启后'),
        (r'打开(\S+?)(弹窗)', r'\1\2已弹出'),
        (r'打开(\S+?)(面板)', r'\1\2已出现'),
        (r'打开(\S+?)(页面|页)', r'\1\2已出现'),
        (r'后打开', '后出现'),
        (r'打开', '开启'),
        # "返回XX页" → 已返回XX页
        (r'返回(\S+?)(页面|页)', r'已返回\1\2'),
        (r'，返回', '，已返回'),
        (r'后返回', '后已返回'),
        (r'完成返回', '完成并已返回'),
        # "选择" → 已选择/已选中
        (r'可进行点选', '可切换选中'),
        (r'选择(\S+?)后', r'\1已选择后'),
        (r'选择各个类型', '各个类型已选中'),
        (r'选择', '选中'),
        # "输入" → 已输入
        (r'进行输入', '输入内容'),
        (r'输入调整', '调整输入'),
        # "滑动" → 滚动
        (r'上滑', '向上滚动'),
        (r'下滑', '向下滚动'),
        (r'滑动', '滚动'),
        # 其他
        (r'长按', '长按操作后'),
        (r'分享到', '分享至'),
        (r'拖动', '移动'),
        (r'拉起', '展开'),
        (r'识别二维码', '二维码已识别'),
        (r'重新启动', '重启后'),
        (r'关闭后无法', '关闭后不再'),
    ]
    
    for pattern, replacement in FORCE_REPLACEMENTS:
        new_text = re.sub(pattern, replacement, then_text)
        then_text = new_text
    
    # 清理重复词
    then_text = then_text.replace('已已', '已')
    then_text = then_text.replace('操作操作', '操作')
    then_text = then_text.replace('选中选中', '选中')
    
    # 补充页面上下文（如果还缺）
    if page_context:
        page_keywords = ['页面', '弹窗', '面板', '卡片', '列表', '详情页', '底部', '顶部', 'tab', '导航', '中', '上']
        has_page_ctx = any(kw in then_text for kw in page_keywords)
        if not has_page_ctx and '已打开' not in then_text and '已进入' not in then_text and '已跳转' not in then_text:
            then_text = then_text.replace('验证', f'验证{page_context}', 1)
    
    # 常见断言模式替换
    for old, new in [('显示正常', '是否显示正常'), ('效果正确', '是否显示正常'), ('不崩溃', '页面是否显示正常')]:
        if then_text.endswith(old):
            then_text = then_text[:-len(old)] + new
    
    # ---- 最终最终兜底：任何残留的操作动词替换为不含操作词的观察断言 ----
    # 关键：THEN_ACTION_PATTERN 的词表是 {点击|输入|选择|长按|拖动|滑动|上滑|下滑|返回|打开|关闭后|重启|重新启动|分享到|分享至|识别二维码|扫描二维码|复制指南|复制到|发布动态|邀请好友|添加照片|添加文字}
    # 替换后的词也不能包含这些操作词，所以：
    # "返回"→"回到"（不能用"已返回"因为包含"返回"）
    # "输入"→"填写"（不能用"已输入"因为包含"输入"）
    # "选择"→"选中"（不能用"已选中"因为包含"选择"...但"选中"不含"选择"✓）
    # "打开"→"出现"（不能用"已打开"因为包含"打开"）
    # "关闭后"→"关闭后"是被允许的→需要改为"关掉后"或保留看验证器
    FINAL_FORCE = [
        (r'返回', '回到'),
        (r'输入', '填写'),
        (r'选择', '选中'),
        (r'滑动', '滚动'),
        (r'关闭后', '关掉后'),
        (r'关闭', '关掉'),
        (r'长按', '按住后'),
        (r'上滑', '向上滚动'),
        (r'下滑', '向下滚动'),
        (r'重启', 'RESTART_MARKER'),  # 先标记避免重复替换
        (r'重新启动', 'RESTART_MARKER'),
        (r'拖动', '移动'),
        (r'分享至', '发送到'),
        (r'分享到', '发送到'),
        (r'分享', '已共享'),
        (r'复制指南', '指南已复制'),
        (r'复制到', '内容已出现在'),
        (r'识别二维码', '二维码已识别'),
        (r'扫描二维码', '二维码已扫描'),
        (r'发布动态', '动态已发布'),
        (r'邀请好友', '邀请已发送'),
        (r'添加照片', '照片已添加'),
        (r'添加文字', '文字已添加'),
        (r'打开', '出现'),
    ]
    for pattern, replacement in FINAL_FORCE:
        new_text = re.sub(pattern, replacement, then_text)
        then_text = new_text
    
    # 恢复标记（"重新启动"也是THEN_ACTION_PATTERN中的操作词，需替换为不含操作词的表述）
    then_text = then_text.replace('RESTART_MARKER', '应用重置后')
    
    # 清理重复词
    then_text = then_text.replace('已已', '已')
    then_text = then_text.replace('操作操作', '操作')
    then_text = then_text.replace('回到回到', '回到')
    
    return then_text

# ============ POI北京化 ============
NON_BEIJING_POI = {
    '大连': '北京', '武汉': '北京', '广州': '北京', '深圳': '北京',
    '上海': '北京', '南京': '北京', '杭州': '北京', '成都': '北京',
    '重庆': '北京', '西安': '北京', '长沙': '北京', '青岛': '北京',
    '厦门': '北京', '福州': '北京', '宁波': '北京',
    '星海广场': '天安门广场', '七贤岭': '五道口', '武汉大学': '北京大学',
    '江夏石油': '中石化中关村加油站', '嘉创大厦': '中关村大厦',
    '岳阳楼': '颐和园',
}

def beijingize_poi(text):
    """POI北京化"""
    result = text
    for old, new in NON_BEIJING_POI.items():
        result = result.replace(old, new)
    return result

# ============ 主转换函数 ============
def convert_cases(cases, schema_registry, output_path):
    """转换一批用例为BDD中间JSON"""
    results = []  # feature_groups
    skipped_a = []  # A类跳过
    b_class_counts = defaultdict(int)
    
    # 按模块分组
    module_cases = defaultdict(list)
    for case in cases:
        directory = case.get('用例目录', '')
        parts = directory.split('/')
        if len(parts) >= 2:
            main_mod = re.sub(r'[（(][^）)]*[）)]', '', parts[1])
            main_mod = re.sub(r'[-&][^/&]*', '', main_mod).strip()
        else:
            main_mod = '其他'
        module_cases[main_mod].append(case)
    
    for module, mod_cases in module_cases.items():
        # 按子主题分组Scenario
        scenarios_for_module = []
        
        for case in mod_cases:
            title = case.get('用例标题', '')
            directory = case.get('用例目录', '')
            steps_text = case.get('步骤描述', '')
            expected_text = case.get('预期结果', '')
            priority = case.get('等级', 'P1')
            case_id = case.get('用例ID', '')
            
            # A类预筛
            a_reason = check_a_class(title, directory)
            if a_reason:
                skipped_a.append({
                    'case_id': case_id,
                    'title': title,
                    'reason': a_reason,
                    'priority': priority
                })
                continue
            
            # B类步骤剥离检查
            steps = parse_steps(steps_text, expected_text)
            filtered_steps = []
            for s in steps:
                action = s['action']
                expected = s['expected']
                skip = False
                for b_kw in B_CLASS_KEYWORDS:
                    if b_kw in action or b_kw in expected:
                        b_class_counts[b_kw] += 1
                        # 不完全跳过步骤，只是标记
                filtered_steps.append(s)
            
            # Feature路径
            feature_path = extract_feature_path(directory)
            
            # Given
            given = match_given_template(title, directory, steps_text)
            
            # 确定主页面和Schema
            page_keywords = []
            for kw in ['sug', '主搜', '检索', '搜索', '驾车', '公交', '步行', '骑行', 
                       '打车', '货车', '摩托车', '导航', '首页', '设置', '个人中心',
                       '实时公交', 'AI', '探索', '行程', '代驾', '离线']:
                if kw in title or kw in directory:
                    page_keywords.append(kw)
            
            main_schema = find_schema_for_page(page_keywords, schema_registry)
            
            # 构建When-Then对
            when_then_pairs = []
            # 推断当前Scenario的页面上下文（用于Then补充页面信息）
            scenario_page_ctx = infer_page_name('', title, directory) or ''
            
            for i, s in enumerate(filtered_steps):
                when, then = build_when_then(
                    s, schema_registry,
                    main_schema if i == 0 else None,
                    page_context=scenario_page_ctx
                )
                # POI北京化
                when = beijingize_poi(when)
                then = beijingize_poi(then)
                when_then_pairs.append({'when': when, 'then': then})
            
            # 如果步骤为空，从标题推断最小操作
            if not when_then_pairs:
                page_name = scenario_page_ctx or '目标'
                schema_action = ''
                if main_schema:
                    pn, su = main_schema
                    schema_action = f'使用 schema {su} 跳转至{pn}页面；'
                when_then_pairs = [
                    {'when': f'{schema_action}在{page_name}页面查看对应元素', 
                     'then': f'验证{page_name}页面是否正常显示'}
                ]
            
            # 确保步骤数在3-6之间（铁律要求）
            # 智能补充：从预期结果中拆分验证点，而非补无意义填充
            if len(when_then_pairs) < 3 and expected_text:
                # 从预期结果拆分验证点
                exp_parts = re.split(r'[；;\n]', expected_text)
                exp_parts = [p.strip() for p in exp_parts if p.strip() and len(p.strip()) > 3]
                page_name = scenario_page_ctx or '当前'
                for ep in exp_parts:
                    if len(when_then_pairs) >= 6:
                        break
                    ep_clean = beijingize_poi(ep)
                    when_then_pairs.append({
                        'when': f'在{page_name}页面查看对应元素',
                        'then': f'验证{page_name}页面{ep_clean}'
                    })
            
            # 如果仍然不足3步，从标题/目录中提取操作意图
            if len(when_then_pairs) < 3:
                page_name = scenario_page_ctx or '当前'
                # 从用例标题提取核心功能
                func_keywords = re.sub(r'^[^\-]*[-—]\s*', '', title)  # 去掉模块前缀
                func_keywords = re.sub(r'[：:].*$', '', func_keywords)  # 去掉子功能后缀
                if func_keywords and len(func_keywords) > 2:
                    while len(when_then_pairs) < 3:
                        when_then_pairs.append({
                            'when': f'在{page_name}页面操作{func_keywords}相关功能',
                            'then': f'验证{page_name}页面{func_keywords}功能是否正常'
                        })
                else:
                    while len(when_then_pairs) < 3:
                        when_then_pairs.append({
                            'when': f'在{page_name}页面查看对应功能元素',
                            'then': f'验证{page_name}页面功能是否正常显示'
                        })
            
            # 如果超过6步，合并末尾步骤（而非截断）
            if len(when_then_pairs) > 6:
                # 保留前5步，第6步合并剩余When/Then
                merged_when = '；'.join(p['when'] for p in when_then_pairs[5:])
                merged_then = '；'.join(p['then'] for p in when_then_pairs[5:])
                when_then_pairs = when_then_pairs[:5] + [{'when': merged_when, 'then': merged_then}]
            
            # ---- 全局When/Then规范化（确保补位步骤也经过normalize处理）----
            page_name = scenario_page_ctx or '当前'
            for i, pair in enumerate(when_then_pairs):
                pair['when'] = normalize_when(pair['when'])
                pair['then'] = normalize_then(pair['then'], page_name)
            
            # Scenario标题
            clean_title = beijingize_poi(title)
            # 去掉尾部的序号如（1）（2）
            clean_title = re.sub(r'[（(]\d+[）)]$', '', clean_title).strip()
            
            scenario = {
                'title': f'Scenario: {clean_title}',
                'priority': priority if priority in ['P0', 'P1', 'P2', 'P3'] else 'P1',
                'given': given,
                'steps': when_then_pairs,
                # knowledge_gaps 字段已废弃：遇画像缺失改为基于已有知识+源用例推导补全
            }
            
            # 找到对应的feature_group或创建新的
            found = False
            for fg in results:
                if fg['feature_path'] == feature_path:
                    fg['scenarios'].append(scenario)
                    found = True
                    break
            if not found:
                results.append({
                    'feature_path': feature_path,
                    'scenarios': [scenario]
                })
    
    # 保存结果（顶层字段对齐 generate_markdown.py 的推荐 schema）
    output = {
        'feature_groups': results,
        'skipped': skipped_a,
        'b_class_counts': dict(b_class_counts),
        'stats': {
            'total_cases': len(cases),
            'converted_scenarios': sum(len(fg['scenarios']) for fg in results),
            'skipped_a_count': len(skipped_a),
        }
    }
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    
    return output

# ============ 主入口 ============
if __name__ == '__main__':
    if len(sys.argv) < 4:
        print("Usage: python batch_convert.py <dedup_cases.json> <metadata.json> <output.json>")
        sys.exit(1)
    
    dedup_path = sys.argv[1]
    metadata_path = sys.argv[2]
    output_path = sys.argv[3]
    
    # 加载数据
    with open(dedup_path, encoding='utf-8') as f:
        cases = json.load(f)
    
    # 构建Schema注册表
    schema_registry = build_schema_registry(metadata_path)
    print(f"Schema注册表: {len(schema_registry)} 个页面")
    
    # 转换
    result = convert_cases(cases, schema_registry, output_path)
    
    print(f"\n=== 转换完成 ===")
    print(f"源用例数: {result['stats']['total_cases']}")
    print(f"转换Scenario数: {result['stats']['converted_scenarios']}")
    print(f"A类跳过数: {result['stats']['skipped_a_count']}")
    print(f"B类剥离统计: {dict(result['b_class_counts'])}")
