#!/usr/bin/env python3
"""
处理84个"待确认"案例 v2：
关键改进：从"裁判结果/处理结果"段落精确提取，而非整段文本匹配
"""

import json
import os
import re
from collections import Counter

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(SKILL_DIR)))

# Load existing index
with open(os.path.join(SKILL_DIR, 'scripts', 'case_index.json'), 'r') as f:
    all_data = json.load(f)

pending = [d for d in all_data if d['result'] == '待确认']

# Classify
compilations = []
nonstandard = []
analysis_articles = []

for d in pending:
    if d.get('case_number'):
        nonstandard.append(d)
    elif any(kw in d.get('filename', '') for kw in ['典型', '指导', '发布', '十大']):
        compilations.append(d)
    else:
        analysis_articles.append(d)

print(f"分类: 汇编文章={len(compilations)}, 非标案例={len(nonstandard)}, 分析文章={len(analysis_articles)}")

def read_file(filepath):
    full_path = os.path.join(PROJECT_DIR, filepath) if not os.path.isabs(filepath) else filepath
    if not os.path.exists(full_path):
        full_path = filepath
    try:
        with open(full_path, 'r', encoding='utf-8') as f:
            return f.read()
    except:
        return ""

# ============================================================
# Section extraction helpers
# ============================================================

def extract_result_section(section):
    """从案例段落中提取'裁判结果/处理结果'子段落"""
    patterns = [
        r'(?:02\s*)?裁判结果[：:.\s]*\n?(.*?)(?:\n\n|\n03|\n典型意义|\n案例|\n\d+[、.．]|\Z)',
        r'(?:02\s*)?处理结果[：:.\s]*\n?(.*?)(?:\n\n|\n03|\n典型意义|\n案例|\n\d+[、.．]|\Z)',
        r'裁判结果[：:.\s]*(.*?)(?:\n\n|\n典型意义|\n案例|\Z)',
        r'处理结果[：:.\s]*(.*?)(?:\n\n|\n典型意义|\n案例|\Z)',
    ]
    for p in patterns:
        m = re.search(p, section, re.DOTALL)
        if m:
            result_text = m.group(1).strip()
            result_text = re.sub(r'[*\n]+', ' ', result_text)
            result_text = re.sub(r'\s+', ' ', result_text).strip()
            if len(result_text) > 10:
                return result_text
    return ""

def extract_significance_section(section):
    """提取'典型意义'子段落"""
    patterns = [
        r'(?:03\s*)?典型意义[：:.\s]*\n?(.*?)(?:\n\n|\n案例|\n\d+[、.．]|\n\d+\s*$|\Z)',
        r'典型意义[：:.\s]*(.*?)(?:\n\n|\n案例|\n\d+[、.．]|\Z)',
    ]
    for p in patterns:
        m = re.search(p, section, re.DOTALL)
        if m:
            sig = m.group(1).strip()
            sig = re.sub(r'[*\n]+', ' ', sig)
            sig = re.sub(r'\s+', ' ', sig).strip()
            if len(sig) > 20:
                return sig[:500]
    return ""

def extract_facts_section(section):
    """提取'案情简介/基本案情'子段落"""
    patterns = [
        r'(?:01\s*)?(?:案情简介|基本案情)[：:.\s]*\n?(.*?)(?:\n\n|\n02|\n裁判结果|\n处理结果|\n典型意义|\n案例|\Z)',
        r'(?:案情简介|基本案情)[：:.\s]*(.*?)(?:\n\n|\n裁判结果|\n处理结果|\n典型意义|\Z)',
    ]
    for p in patterns:
        m = re.search(p, section, re.DOTALL)
        if m:
            facts = m.group(1).strip()
            facts = re.sub(r'[*\n]+', ' ', facts)
            facts = re.sub(r'\s+', ' ', facts).strip()
            if len(facts) > 15:
                return facts
    return ""

# ============================================================
# Classification from result section only
# ============================================================

def classify_result_from_text(result_text, case_type):
    """从裁判结果文本分类——只处理确定的文本"""
    if not result_text:
        return ""
    
    if case_type == "刑事":
        if any(kw in result_text for kw in ['改判无罪', '宣告无罪', '不构成犯罪']):
            return "无罪"
        if any(kw in result_text for kw in ['不起诉']):
            return "不起诉"
        if any(kw in result_text for kw in ['缓刑']):
            if any(kw in result_text for kw in ['判处', '有期徒刑', '拘役']):
                return "有罪（缓刑）"
        if any(kw in result_text for kw in ['判处有期徒刑', '判处罚金', '以侵犯商业秘密罪']):
            if '驳回上诉' in result_text or '维持原判' in result_text:
                return "有罪（维持原判）"
            return "有罪"
        if any(kw in result_text for kw in ['提起公诉', '移送审查起诉']):
            return "有罪"
    
    elif case_type == "民事":
        if any(kw in result_text for kw in ['驳回上诉', '维持原判']):
            return "驳回（二审维持）"
        if '驳回' in result_text and any(kw in result_text for kw in ['诉讼请求', '全部请求']):
            return "驳回"
        if '撤销' in result_text and '原判' in result_text:
            if '发回' in result_text:
                return "改判（发回重审）"
            return "改判"
        if any(kw in result_text for kw in ['赔偿', '停止侵害', '停止侵权']):
            if '全部' in result_text:
                return "支持（全部）"
            return "支持（部分）"
        if '撤诉' in result_text or '准予撤回' in result_text:
            return "准予撤诉"
        if '调解' in result_text:
            return "调解结案"
    
    elif case_type == "行政":
        if any(kw in result_text for kw in ['罚款', '没收', '责令停止', '行政处罚']):
            if '撤销' in result_text and '处罚' in result_text:
                return "撤销处罚"
            return "维持处罚"
        if '驳回' in result_text and any(kw in result_text for kw in ['诉讼请求', '上诉', '起诉']):
            return "维持处罚"
        if '维持' in result_text:
            return "维持处罚"
        if '撤销' in result_text and '处罚' in result_text:
            return "撤销处罚"
    
    return ""

def classify_result_fallback(section, case_type):
    """退一步：从整段文本中提取含判决关键词的句子"""
    sentences = re.split(r'[。；\n]', section)
    judgment_sentences = []
    for s in sentences:
        s = s.strip()
        if len(s) < 10:
            continue
        if any(kw in s for kw in ['判处', '判决', '裁定', '罚款', '赔偿', '罚金',
                                    '有期徒刑', '不起诉', '驳回', '维持', '撤销',
                                    '责令', '处罚', '撤诉', '调解']):
            judgment_sentences.append(s)
    
    if judgment_sentences:
        combined = '。'.join(judgment_sentences[:3])
        return classify_result_from_text(combined, case_type)
    return ""

# ============================================================
# Other classifiers (reused from v1, with section-specific context)
# ============================================================

def classify_secret_type(text):
    has_tech = any(kw in text for kw in ['技术秘密', '技术信息'])
    has_biz = any(kw in text for kw in ['经营秘密', '经营信息', '客户名单', '客户信息'])
    if has_tech and has_biz:
        return "混合"
    elif has_tech:
        return "技术秘密"
    elif has_biz:
        return "经营秘密"
    return "待确认"

def classify_carrier(text):
    carriers = []
    carrier_map = {
        "源代码/软件": ["源代码", "源码", "计算机软件", "软件代码", "算法"],
        "配方/成分": ["配方", "配料", "成分比例", "原料配比"],
        "工艺/工艺参数": ["工艺", "工艺流程", "生产工艺", "工艺参数", "技术参数", "操作规程", "SOP"],
        "图纸/设计图": ["图纸", "设计图", "工程图", "数模", "三维模型"],
        "客户名单/客户信息": ["客户名单", "客户信息", "客户资料", "客户列表", "客户数据"],
        "投标信息/报价": ["投标", "报价", "标书", "招标"],
        "技术数据/技术资料": ["技术数据", "技术资料", "技术方案", "技术文件", "试验数据", "测试数据"],
        "经营策略/商业模式": ["经营策略", "商业模式", "营销方案", "采购渠道", "供应商信息", "定价"],
        "研发数据": ["研发数据", "实验数据", "研发成果", "研发记录", "临床试验"],
    }
    for label, keywords in carrier_map.items():
        for kw in keywords:
            if kw in text:
                carriers.append(label)
                break
    return carriers if carriers else ["待确认"]

def classify_behavior(text):
    behaviors = []
    behavior_map = {
        "离职员工带走": ["离职", "跳槽", "辞职", "退休后"],
        "在职员工泄露": ["在职", "工作期间", "利用职务"],
        "第三人获取/使用": ["第三人", "新公司", "竞争对手", "他人获取"],
        "共同侵权": ["共同侵权", "伙同", "合谋", "配合"],
        "电子侵入/非法获取": ["电子侵入", "非法访问", "越权", "拷贝", "窃取", "盗取", "U盘", "黑客"],
        "违反保密义务": ["保密义务", "保密协议", "保密制度", "违反保密"],
        "违反竞业限制": ["竞业限制", "竞业禁止"],
        "为境外窃取": ["境外", "外国公司", "外资", "为境外"],
    }
    for label, keywords in behavior_map.items():
        for kw in keywords:
            if kw in text:
                behaviors.append(label)
                break
    return behaviors if behaviors else ["待确认"]

def classify_focus(text):
    focuses = []
    focus_map = {
        "三性认定": ["不为公众所知悉", "秘密性", "价值性", "实用性", "非公知性", "商业秘密构成"],
        "密点固定": ["秘密点", "密点", "技术信息的具体内容", "主张保护的技术"],
        "接触+实质相同": ["接触", "实质性相似", "实质相同", "同一性"],
        "反向工程抗辩": ["反向工程", "逆向工程"],
        "独立开发抗辩": ["独立开发", "自行研发", "自主研发"],
        "客户自愿跟随": ["客户自愿", "客户自行选择", "客户主动"],
        "损失计算/违法所得": ["损失数额", "损失计算", "违法所得", "利润损失", "赔偿数额", "侵权获利"],
        "惩罚性赔偿": ["惩罚性赔偿", "倍数赔偿"],
        "举证责任/举证妨碍": ["举证责任", "举证妨碍", "书证提出", "证据保全"],
        "保密措施合理性": ["保密措施", "合理保密", "相应保密"],
        "信息已公知": ["为公众所知悉", "已公开", "公知技术", "公知信息", "专利公开"],
        "竞业限制效力": ["竞业限制效力", "竞业禁止效力", "竞业补偿"],
        "刑民交叉": ["刑民交叉", "刑事民事", "先刑后民", "先民后刑"],
        "管辖异议": ["管辖权异议", "管辖异议"],
    }
    for label, keywords in focus_map.items():
        for kw in keywords:
            if kw in text:
                focuses.append(label)
                break
    return focuses if focuses else ["待确认"]

def classify_industry(text):
    industry_map = {
        "制造业": ["制造", "生产", "工厂", "化工", "机械", "电子", "汽车", "零件", "设备", "材料", "模具", "纺织", "卫浴", "电磁阀"],
        "IT软件互联网": ["软件", "互联网", "信息技术", "网络", "数据", "算法", "代码", "计算机", "AI", "智能"],
        "医药化工": ["医药", "药品", "生物", "化工", "医疗", "发酵", "化学", "生物技术"],
        "教育培训": ["教育", "培训", "咨询", "学校"],
        "物流运输": ["物流", "运输", "货运", "快递", "仓储"],
        "金融投资": ["金融", "投资", "证券", "银行", "基金", "保险"],
        "餐饮食品": ["餐饮", "食品", "饮料", "酒"],
        "珠宝工艺品": ["珠宝", "首饰", "工艺品"],
        "农业种业": ["农业", "种业", "种植", "养殖", "农药", "化肥", "林果"],
        "建筑工程": ["建筑", "工程", "施工", "装饰", "建材"],
        "商贸零售": ["商贸", "零售", "贸易", "进出口", "销售"],
    }
    for label, keywords in industry_map.items():
        for kw in keywords:
            if kw in text[:4000]:
                return label
    return "其他"

def extract_landmark(filename, content):
    if '指导' in filename and ('指导性案例' in filename or '指导性案例' in content[:500]):
        return "指导性案例"
    if '最高法' in filename or '最高人民法院' in content[:300]:
        if '典型' in filename or '典型' in content[:300]:
            return "典型案例（最高人民法院发布）"
    if '公安部' in filename or '公安部' in content[:300]:
        return "典型案例（公安部发布）"
    if '市场监管总局' in filename or ('总局' in filename and '典型' in filename):
        return "典型案例（市场监管总局发布）"
    if '最高检' in filename or '检察' in filename:
        return "典型案例（最高人民检察院发布）"
    local_markers = ['上海', '深圳', '浙江', '广东', '江苏', '重庆', '山东', '杭州', '郑州', '福建']
    for marker in local_markers:
        if marker in filename and ('典型' in filename or '发布' in filename):
            return "典型案例（地方法院发布）"
    if '典型' in filename:
        return "典型案例"
    return "普通案例"

def extract_case_number(text):
    patterns = [
        r'[（(](\d{4})[）)]([^,\s，。]{2,30}号)',
    ]
    for p in patterns:
        m = re.search(p, text)
        if m:
            return f"（{m.group(1)}）{m.group(2)}"
    return ""

def extract_court(text, default=""):
    for p in [r'审理法院[:：]\s*(.+)', r'(.{2,15}人民法院)', r'(.{2,10}中级法院)']:
        m = re.search(p, text[:800])
        if m:
            return m.group(1).strip()
    return default

# ============================================================
# Split compilation into sub-cases (improved)
# ============================================================

def split_compilation_cases(content, filename):
    """Split compilation article into individual cases"""
    cases = []
    
    # Pattern 1: "案例一/案例1" headers
    case_pattern = re.compile(
        r'(?:\*\*)?案例\s*([一二三四五六七八九十\d]+)[、|\s：:]*\s*\**\s*(.{2,60}?)(?:\n|$)',
        re.MULTILINE
    )
    matches = list(case_pattern.finditer(content))
    if len(matches) >= 2:
        for i, m in enumerate(matches):
            start = m.start()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
            section = content[start:end]
            title = m.group(2).strip().rstrip('*').strip('：: ').strip()
            if title:
                cases.append({'title': title, 'section': section, 'index': i + 1})
    
    # Pattern 2: Numbered "一、二、三" with case-like content
    if not cases:
        num_pattern = re.compile(
            r'(?:^|\n)\s*[*\*]*\s*([一二三四五六七八九十]+)[、.．]\s*(.{2,60}?)(?:\n|$)',
            re.MULTILINE
        )
        matches = list(num_pattern.finditer(content))
        if len(matches) >= 2:
            for i, m in enumerate(matches):
                start = m.start()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
                section = content[start:end]
                title = m.group(2).strip().rstrip('*').strip()
                if title and any(kw in section[:800] for kw in ['商业秘密', '技术秘密', '经营秘密', '侵犯', '侵害']):
                    cases.append({'title': title, 'section': section, 'index': i + 1})
    
    # Pattern 3: "01 基本案情" style headers
    if not cases:
        section_pattern = re.compile(
            r'(?:^|\n)\s*(?:\*\*)?\s*(?:案例)?\s*(\d+)[、.．\s]+\s*(.{2,60}?)(?:\n|$)',
            re.MULTILINE
        )
        matches = list(section_pattern.finditer(content))
        if len(matches) >= 2:
            for i, m in enumerate(matches):
                start = m.start()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
                section = content[start:end]
                title = m.group(2).strip().rstrip('*').strip()
                if title and any(kw in section[:800] for kw in ['商业秘密', '技术秘密', '经营秘密', '侵犯', '侵害']):
                    cases.append({'title': title, 'section': section, 'index': i + 1})
    
    # Pattern 4: Sections separated by "基本案情" or "案情简介" headers
    if not cases:
        facts_pattern = re.compile(
            r'((?:基本)?案情简介|案情简介|案情概述)[：:.\s]*',
            re.MULTILINE
        )
        matches = list(facts_pattern.finditer(content))
        if len(matches) >= 2:
            for i, m in enumerate(matches):
                start = m.start()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
                section = content[start:end]
                # Try to find a title before this section
                pre_text = content[max(0, start-100):start]
                title_match = re.search(r'(.{2,50})$', pre_text)
                title = title_match.group(1).strip() if title_match else f"案例{i+1}"
                title = re.sub(r'[*\n]+', '', title).strip()
                if any(kw in section[:800] for kw in ['商业秘密', '技术秘密', '经营秘密', '侵犯', '侵害']):
                    cases.append({'title': title or f"案例{i+1}", 'section': section, 'index': i + 1})
    
    # Fallback: entire article as one case
    if not cases:
        name = re.sub(r'^\d+_', '', filename.replace('.md', ''))
        cases.append({'title': name[:80], 'section': content, 'index': 1})
    
    return cases

def is_trade_secret_case(title, section):
    """Check if a sub-case is actually about trade secrets"""
    # Must have trade secret keywords in title or first 500 chars of section
    text = title + " " + section[:500]
    if any(kw in text for kw in ['商业秘密', '技术秘密', '经营秘密', '侵犯商业秘密', '侵害商业秘密', '侵害技术秘密', '侵害经营秘密']):
        return True
    # If title clearly indicates non-trade-secret IP
    if any(kw in title for kw in ['著作权', '商标', '假冒注册商标', '专利权权属']) and not any(kw in title for kw in ['商业秘密', '技术秘密']):
        return False
    return True

# ============================================================
# Process compilation articles
# ============================================================

def process_compilation(d):
    content = read_file(d['filepath'])
    if not content:
        return None
    
    filename = d.get('filename', '')
    case_type = d['case_type']
    landmark = d.get('landmark', '') or extract_landmark(filename, content)
    
    cases = split_compilation_cases(content, filename)
    
    # Filter to trade secret cases only
    cases = [c for c in cases if is_trade_secret_case(c['title'], c['section'])]
    
    entries = []
    for c in cases:
        section = c['section']
        
        # Extract specific sections
        result_text = extract_result_section(section)
        facts_text = extract_facts_section(section)
        sig_text = extract_significance_section(section)
        
        # Classify result from result section only
        result = classify_result_from_text(result_text, case_type)
        if not result:
            result = classify_result_fallback(section, case_type)
        
        # Classify from facts section (more contextual)
        classify_text = facts_text if facts_text else section[:3000]
        secret_type = classify_secret_type(classify_text)
        carrier = classify_carrier(classify_text)
        behavior = classify_behavior(classify_text)
        focus = classify_focus(classify_text)
        industry = classify_industry(classify_text)
        
        # Summary: prefer result_text, fallback to facts
        summary = result_text if result_text else ""
        if not summary and facts_text:
            summary = facts_text[:400]
        if not summary:
            summary = "待确认"
        
        # Build title
        case_number = extract_case_number(section)
        title = c['title']
        if case_number:
            display_title = case_number
        else:
            display_title = title
        
        entry = {
            'case_number': case_number,
            'case_name': title,
            'title': display_title,
            'case_type': case_type,
            'court': extract_court(section, d.get('court', '')) or '待确认',
            'court_level': '待确认',
            'date': d.get('date', '待确认'),
            'secret_type': secret_type,
            'carrier': carrier,
            'behavior': behavior,
            'focus': focus,
            'result': result or '待确认',
            'landmark': landmark,
            'industry': industry,
            'filepath': d['filepath'],
            'filename': filename,
            'summary': summary,
            'typical_significance': sig_text,
            'source_article': filename,
            'sub_case_index': c['index'],
            'is_compilation_subcase': True
        }
        entries.append(entry)
    
    return entries

# Process compilations
print("\n=== 处理典型案例汇编文章 ===")
compilation_entries = []
for d in compilations:
    entries = process_compilation(d)
    if entries:
        compilation_entries.extend(entries)

print(f"汇编文章拆分: {len(compilations)}篇 → {len(compilation_entries)}个子案例")

# Stats
print("\n裁判结果分布:")
for r, c in Counter(e['result'] for e in compilation_entries).most_common():
    print(f"  {r}: {c}")

print("\n秘密类型分布:")
for r, c in Counter(e['secret_type'] for e in compilation_entries).most_common():
    print(f"  {r}: {c}")

has_sig = [e for e in compilation_entries if e.get('typical_significance')]
print(f"\n有典型意义: {len(has_sig)}/{len(compilation_entries)}")
has_summary = [e for e in compilation_entries if e.get('summary') and e['summary'] != '待确认']
print(f"有裁判要旨: {len(has_summary)}/{len(compilation_entries)}")

# ============================================================
# Process non-standard cases
# ============================================================

print("\n=== 处理有案号·格式非标案例 ===")
nonstandard_entries = []

for d in nonstandard:
    content = read_file(d['filepath'])
    if not content:
        nonstandard_entries.append(d)
        continue
    
    # Try to extract result from full content
    result = ""
    
    # 1. Try finding "裁判结果" or "判决如下" or "裁定如下" section
    result_patterns = [
        r'(?:裁判结果|判决如下|裁定如下)[：:.\s]*(.*?)(?:\n\n|\n综上|\n据此|\n如不服|\Z)',
        r'(?:判决如下|裁定如下)[，,：:](.*?)(?:\n\n|\n如不服|\Z)',
    ]
    for p in result_patterns:
        m = re.search(p, content, re.DOTALL)
        if m:
            result_text = m.group(1).strip()
            result_text = re.sub(r'[*\n]+', ' ', result_text)
            result_text = re.sub(r'\s+', ' ', result_text).strip()
            result = classify_result_from_text(result_text, d['case_type'])
            if result:
                break
    
    # 2. Try last 30% of document
    if not result:
        last_part = content[len(content)*7//10:]
        result = classify_result_from_text(last_part, d['case_type'])
    
    # 3. Special handling
    if not result:
        if '仲裁' in content and '撤销' in content:
            result = "撤销仲裁裁决"
        elif '管辖' in content and ('异议' in content or '移送' in content):
            result = "管辖裁定"
        elif '发回重审' in content:
            result = "改判（发回重审）"
        elif '评析' in d.get('filename', '') or '以案' in d.get('filename', ''):
            result = "待确认（评析文章）"
        elif '裁定' in content and '撤回' in content:
            result = "准予撤诉"
    
    d['result'] = result or '待确认'
    
    # Re-extract other fields
    if d.get('secret_type') in ['待确认', None]:
        d['secret_type'] = classify_secret_type(content[:5000])
    if d.get('carrier') == ['待确认'] or not d.get('carrier'):
        d['carrier'] = classify_carrier(content[:5000])
    if d.get('behavior') == ['待确认'] or not d.get('behavior'):
        d['behavior'] = classify_behavior(content[:5000])
    if d.get('focus') == ['待确认'] or not d.get('focus'):
        d['focus'] = classify_focus(content[:5000])
    
    # Re-extract summary
    if not d.get('summary') or d['summary'] == '待确认':
        m = re.search(r'本院(?:认为|审查认为)[，,：:](.*?)(?:\n\n|\n综上|\n据此|\n如不服|\Z)', content, re.DOTALL)
        if m:
            summary = m.group(1).strip()
            summary = re.sub(r'\s+', ' ', summary)
            d['summary'] = summary[:500]
        else:
            # Try "判决如下" section
            m = re.search(r'(?:判决如下|裁定如下)[，,：:](.*?)(?:\n\n|\n如不服|\Z)', content, re.DOTALL)
            if m:
                d['summary'] = re.sub(r'\s+', ' ', m.group(1).strip())[:500]
    
    nonstandard_entries.append(d)

print(f"非标案例补全: {len(nonstandard_entries)}个")
print("裁判结果分布:")
for r, c in Counter(d['result'] for d in nonstandard_entries).most_common():
    print(f"  {r}: {c}")

# ============================================================
# Analysis articles
# ============================================================

print("\n=== 法律分析文章 ===")
analysis_entries = []
for d in analysis_articles:
    d['result'] = '法律分析文章（非案例）'
    d['is_analysis_article'] = True
    analysis_entries.append(d)
    print(f"  {d['filename'][:60]}")

# ============================================================
# Save
# ============================================================

print(f"\n=== 汇总 ===")
print(f"  汇编子案例: {len(compilation_entries)}")
print(f"  非标案例: {len(nonstandard_entries)}")
print(f"  分析文章: {len(analysis_entries)}")

output = {
    'compilation_entries': compilation_entries,
    'nonstandard_entries': nonstandard_entries,
    'analysis_entries': analysis_entries
}

output_path = os.path.join(SKILL_DIR, 'scripts', 'pending_processed.json')
with open(output_path, 'w', encoding='utf-8') as f:
    json.dump(output, f, ensure_ascii=False, indent=2)

print(f"\n结果已保存: {output_path}")

# Print samples
print("\n=== 汇编子案例样例 ===")
for e in compilation_entries[:3]:
    print(f"  {e['title'][:50]}")
    print(f"    类型: {e['case_type']} | 秘密: {e['secret_type']} | 结果: {e['result']}")
    print(f"    典型意义: {e['typical_significance'][:80] if e['typical_significance'] else '无'}")
    print(f"    裁判要旨: {e['summary'][:80]}")
    print()

print("\n=== 非标案例样例 ===")
for e in nonstandard_entries[:5]:
    print(f"  {e.get('case_number', '无')}: {e['result']} | {e.get('filename', '')[:50]}")
