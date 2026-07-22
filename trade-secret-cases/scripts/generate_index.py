#!/usr/bin/env python3
"""
商业秘密案例批量索引生成器 v2
修复：裁判结果误判、密点载体/争议焦点过度标注、裁判要旨提取不准
"""

import os
import re
import glob
import json
from collections import Counter

# ============================================================
# 辅助函数：上下文感知的关键词匹配
# ============================================================

def find_context_window(content, keyword, window=80):
    """找到所有keyword出现位置，返回前后window字符的上下文"""
    contexts = []
    start = 0
    while True:
        idx = content.find(keyword, start)
        if idx < 0:
            break
        ctx_start = max(0, idx - window)
        ctx_end = min(len(content), idx + len(keyword) + window)
        contexts.append(content[ctx_start:ctx_end])
        start = idx + len(keyword)
    return contexts

def keyword_in_context(content, keywords, context_markers, window=80):
    """关键词在特定上下文中出现才算命中"""
    for kw in keywords:
        contexts = find_context_window(content, kw, window)
        for ctx in contexts:
            if any(marker in ctx for marker in context_markers):
                return True
    return False

def get_judgment_section(content):
    """提取判决/裁定结果部分（文档末尾的判决段落）"""
    # 查找最后一次出现的判决/裁定标记
    judgment_markers = ["判决如下", "裁定如下", "决定如下"]
    last_idx = -1
    for marker in judgment_markers:
        idx = content.rfind(marker)
        if idx > last_idx:
            last_idx = idx

    if last_idx >= 0:
        return content[last_idx:last_idx + 500]
    return ""

def get_final_reasoning(content):
    """提取最后一次'本院认为'段落（最终裁判理由）"""
    markers = ["本院再审认为", "本院审查认为", "本院二审认为", "本院认为"]
    for marker in markers:
        # 找最后一次出现
        idx = content.rfind(marker)
        if idx >= 0:
            after = content[idx + len(marker):]
            # 截取到判决部分
            end_markers = ["判决如下", "裁定如下", "综上所述", "依照《", "审判长", "审 判 长"]
            end_idx = len(after)
            for em in end_markers:
                ei = after.find(em)
                if ei > 0 and ei < end_idx:
                    end_idx = ei
            return after[:end_idx].strip()
    return ""


# ============================================================
# 受控词表：分类函数
# ============================================================

def classify_secret_type(content):
    """秘密类型（单选）"""
    has_tech = "技术秘密" in content or "技术信息" in content[:3000]
    has_biz = "经营秘密" in content or "经营信息" in content[:3000]
    if has_tech and has_biz:
        return "混合"
    elif has_tech:
        return "技术秘密"
    elif has_biz:
        return "经营秘密"
    return "待确认"

def classify_carrier(content):
    """密点载体（多选）- 上下文感知匹配"""
    # 密点载体的上下文标记：关键词需出现在这些标记附近
    context_markers = [
        "商业秘密", "密点", "秘密点", "技术信息", "经营信息",
        "技术秘密", "经营秘密", "主张保护", "秘密内容",
        "构成商业秘密", "属于商业秘密", "商业秘密的"
    ]

    rules = {
        "源代码/软件": ["源代码", "源码", "计算机软件", "软件代码", "程序代码"],
        "配方/成分": ["配方", "配料比", "成分表", "配方表"],
        "工艺/工艺参数": ["工艺参数", "工艺流程", "生产工艺", "作业指导书", "操作规程", "涂布工艺", "硫化工艺"],
        "图纸/设计图": ["图纸", "设计图", "工程图", "电路图", "结构图"],
        "客户名单/客户信息": ["客户名单", "客户信息", "客户资料", "客户档案", "客户名录"],
        "投标信息/报价": ["投标", "报价单", "标书"],
        "技术数据/技术资料": ["技术数据", "技术资料", "技术参数", "技术指标", "技术文档"],
        "经营策略/商业模式": ["经营策略", "商业模式", "营销计划", "定价政策", "经营计划", "销售策略"],
        "研发数据": ["研发数据", "实验数据", "测试数据", "试验数据"],
    }

    matched = []
    for label, keywords in rules.items():
        # 精确匹配优先
        for kw in keywords:
            if kw in content:
                # 检查上下文
                if keyword_in_context(content, [kw], context_markers, window=100):
                    matched.append(label)
                    break
        # 宽松匹配：某些关键词本身就足够精确（如"客户名单"）
        if label not in matched:
            for kw in keywords:
                if kw in content and kw in ["客户名单", "源代码", "源码", "配方", "投标", "标书",
                                             "惩罚性赔偿", "反向工程", "作业指导书", "电路图",
                                             "工艺参数", "工艺流程", "设计图", "工程图"]:
                    matched.append(label)
                    break

    if not matched:
        # fallback: 检查"工艺"这个宽泛词是否在商业秘密语境中出现
        if keyword_in_context(content, ["工艺"], context_markers, window=80):
            matched.append("工艺/工艺参数")
        if keyword_in_context(content, ["图纸"], context_markers, window=80):
            matched.append("图纸/设计图")

    if not matched:
        return ["其他"]
    return list(set(matched))

def classify_behavior(content):
    """行为类型（多选）"""
    matched = []

    if any(kw in content for kw in ["离职", "辞职", "跳槽", "离开公司", "离开原公司"]):
        matched.append("离职员工带走")
    if any(kw in content for kw in ["在职期间", "在职员工"]):
        if any(kw in content for kw in ["泄露", "披露", "窃取", "出售"]):
            matched.append("在职员工泄露")
    if any(kw in content for kw in ["第三人", "非法获取", "窃取", "盗窃"]):
        matched.append("第三人获取/使用")
    if any(kw in content for kw in ["共同侵权", "共同实施", "共同侵犯", "共同投资成立", "共同成立"]):
        matched.append("共同侵权")
    if any(kw in content for kw in ["电子侵入", "非法访问", "黑客", "越权访问", "木马", "恶意侵入"]):
        matched.append("电子侵入/非法获取")
    if any(kw in content for kw in ["保密协议", "保密义务", "违反保密", "保密约定", "保密承诺"]):
        matched.append("违反保密义务")
    if any(kw in content for kw in ["竞业限制", "竞业禁止"]):
        matched.append("违反竞业限制")
    if any(kw in content for kw in ["为境外", "境外机构", "外国公司窃取"]):
        matched.append("为境外窃取")

    if not matched:
        return ["待确认"]
    return list(set(matched))

def classify_focus(content):
    """争议焦点（多选）- 上下文感知，减少误报"""
    matched = []

    # 三性认定：非公知性、保密性、价值性争议
    if any(kw in content for kw in ["不为公众所知悉", "非公知性", "秘密性", "公知技术", "已为公众所知悉"]):
        matched.append("三性认定")
    elif "公知" in content and "技术" in content:
        if keyword_in_context(content, ["公知"], ["商业秘密", "技术秘密", "秘密性", "知悉"], window=100):
            matched.append("三性认定")

    # 密点固定
    if any(kw in content for kw in ["密点", "秘密点", "技术秘点"]):
        matched.append("密点固定")

    # 接触+实质相同
    if any(kw in content for kw in ["实质性相似", "实质相同", "同一性"]):
        matched.append("接触+实质相同")

    # 反向工程抗辩
    if any(kw in content for kw in ["反向工程", "逆向工程"]):
        matched.append("反向工程抗辩")

    # 独立开发抗辩
    if any(kw in content for kw in ["独立开发", "自行研发", "自主研发"]):
        matched.append("独立开发抗辩")

    # 客户自愿跟随
    if any(kw in content for kw in ["自愿选择", "客户自愿", "自行选择", "自愿跟随"]):
        matched.append("客户自愿跟随")
    elif "自愿" in content and "客户" in content:
        if keyword_in_context(content, ["自愿"], ["客户", "交易", "选择", "跟随"], window=80):
            matched.append("客户自愿跟随")

    # 损失计算/违法所得
    if any(kw in content for kw in ["损失数额", "损失计算", "违法所得", "非法获利", "权利人损失", "造成重大损失", "造成损失"]):
        matched.append("损失计算/违法所得")

    # 惩罚性赔偿
    if "惩罚性赔偿" in content:
        matched.append("惩罚性赔偿")

    # 举证责任/举证妨碍
    if any(kw in content for kw in ["举证责任", "举证妨碍", "书证提出命令"]):
        matched.append("举证责任/举证妨碍")

    # 保密措施合理性
    if any(kw in content for kw in ["保密措施", "相应保密措施", "合理保密", "适当保密"]):
        matched.append("保密措施合理性")

    # 信息已公知（作为抗辩）
    if any(kw in content for kw in ["已公知", "公知技术", "已为公众所知悉", "公开销售", "公开发表"]):
        matched.append("信息已公知")

    # 竞业限制效力
    if any(kw in content for kw in ["竞业限制", "竞业禁止"]):
        if any(kw in content for kw in ["效力", "有效", "无效", "补偿金", "经济补偿", "未支付补偿"]):
            matched.append("竞业限制效力")

    # 刑民交叉
    if any(kw in content for kw in ["刑民交叉", "先刑后民", "刑事附带民事"]):
        matched.append("刑民交叉")
    elif "刑事" in content and "民事" in content and any(kw in content for kw in ["再审", "改判", "先行后民", "交叉"]):
        matched.append("刑民交叉")

    # 管辖异议 - 需要精确匹配，不能只匹配"管辖"
    if any(kw in content for kw in ["管辖权异议", "管辖异议", "移送管辖"]):
        matched.append("管辖异议")

    if not matched:
        return ["其他"]
    return list(set(matched))

def classify_result(content, case_type):
    """裁判结果（单选）- 从判决部分提取，避免辩护词干扰"""
    # 获取判决结果段落（文档末尾）
    judgment = get_judgment_section(content)
    # 同时看文档最后2000字（包含最终裁判）
    tail = content[-2000:] if len(content) > 2000 else content
    judgment_text = judgment + " " + tail

    if case_type == "刑事":
        # 先检查再审改判
        if "再审" in content:
            # 再审案件：看再审判决结果
            if "无罪" in judgment_text and ("改判" in judgment_text or "撤销" in judgment_text or "再审" in tail):
                return "无罪（再审改判）"
            if "维持" in judgment_text and "再审" in tail:
                return "有罪（再审维持）"
            if "改判" in judgment_text and "再审" in tail:
                return "改判（再审）"

        # 检查判决结果中的关键词（不是辩护词中的）
        if "宣告无罪" in judgment_text or "判决如下" in judgment_text and "无罪" in judgment_text:
            return "无罪"
        if "免予刑事处罚" in judgment_text:
            return "免予刑事处罚"
        if "撤回起诉" in judgment_text or "准许撤诉" in judgment_text:
            return "撤回起诉"
        if "维持原判" in judgment_text or ("驳回上诉" in judgment_text and "维持" in judgment_text):
            return "有罪（维持原判）"
        if "改判" in judgment_text:
            return "改判"
        if any(kw in judgment_text for kw in ["有期徒刑", "罚金", "拘役", "管制"]):
            if "缓刑" in judgment_text:
                return "有罪（缓刑）"
            return "有罪"
        # fallback: 看全文但排除辩护词部分
        # 查找"请求宣告无罪"之后的内容
        defense_end = content.rfind("请求宣告无罪")
        if defense_end >= 0:
            after_defense = content[defense_end:]
            if "无罪" not in after_defense[10:]:  # 排除辩护词本身的无罪
                if any(kw in after_defense for kw in ["有期徒刑", "罚金", "拘役"]):
                    return "有罪"
        return "待确认"

    elif case_type == "民事":
        if "调解" in judgment_text and ("调解书" in judgment_text or "调解协议" in judgment_text):
            return "调解结案"
        if any(kw in judgment_text for kw in ["准许撤诉", "准予撤诉", "按撤诉处理"]):
            return "准予撤诉"
        if "管辖" in judgment_text and any(kw in judgment_text for kw in ["移送", "管辖权异议成立"]):
            return "管辖裁定"
        if "驳回上诉" in judgment_text and "维持" in judgment_text:
            # 二审维持一审判决
            # 判断一审是什么结果
            if "驳回" in content and "诉讼请求" in content[:content.find("驳回上诉")]:
                return "驳回（二审维持）"
            if "支持" in content and "诉讼请求" in content[:content.find("驳回上诉")]:
                return "支持（二审维持）"
            return "维持原判"
        if "撤销" in judgment_text and any(kw in judgment_text for kw in ["原判", "一审判决", "原审判决", "原裁定"]):
            return "改判"
        if "驳回" in judgment_text and any(kw in judgment_text for kw in ["诉讼请求", "全部诉请", "上诉请求"]):
            return "驳回"
        if "支持" in judgment_text and any(kw in judgment_text for kw in ["诉讼请求", "全部诉请"]):
            if "部分" in judgment_text or "部分支持" in judgment_text:
                return "部分支持"
            return "支持全部诉请"
        if "部分支持" in judgment_text or "部分予以支持" in judgment_text:
            return "部分支持"
        return "待确认"

    elif case_type == "行政":
        # 优先看判决结果段落
        actual_judgment = get_judgment_section(content)
        if actual_judgment:
            if "撤销" in actual_judgment and any(kw in actual_judgment for kw in ["行政处罚", "处罚决定", "被诉行政行为"]):
                return "撤销处罚"
            if "变更" in actual_judgment and "处罚" in actual_judgment:
                return "变更处罚"
            if "维持" in actual_judgment and any(kw in actual_judgment for kw in ["行政处罚", "处罚决定", "被诉行政行为"]):
                return "维持处罚"
            if "驳回上诉" in actual_judgment and "维持" in actual_judgment:
                return "维持处罚"
            if "驳回" in actual_judgment and any(kw in actual_judgment for kw in ["诉讼请求", "起诉", "上诉"]):
                return "维持处罚"
        # fallback to judgment_text
        if "撤销" in judgment_text and any(kw in judgment_text for kw in ["行政处罚", "处罚决定", "被诉行政行为"]):
            # 但要排除"诉请撤销"/"请求撤销"等原告请求语境
            if not any(kw in judgment_text for kw in ["诉请撤销", "请求撤销", "申请撤销"]):
                return "撤销处罚"
        if "维持" in judgment_text and any(kw in judgment_text for kw in ["行政处罚", "处罚决定", "被诉行政行为"]):
            return "维持处罚"
        if "驳回上诉" in judgment_text and "维持" in judgment_text:
            return "维持处罚"
        if "驳回" in judgment_text and any(kw in judgment_text for kw in ["诉讼请求", "起诉", "上诉"]):
            return "维持处罚"
        return "待确认"

    return "待确认"

def classify_landmark(filepath, content):
    """典型案例级别（单选）"""
    filename = os.path.basename(filepath)
    all_text = filename + " " + content[:2000]

    if "指导性案例" in all_text or "指导案例" in all_text:
        return "指导性案例"
    if "公报" in all_text:
        return "公报案例"
    if "典型" in all_text:
        if "最高法" in all_text or "最高人民法院" in all_text:
            return "典型案例（最高人民法院发布）"
        elif "最高检" in all_text or "最高人民检察院" in all_text:
            return "典型案例（最高人民检察院发布）"
        elif "公安" in all_text:
            return "典型案例（公安部发布）"
        elif "市场监管" in all_text or "市监" in all_text or "工商" in all_text:
            return "典型案例（市场监管总局发布）"
        elif "法院" in all_text:
            return "典型案例（地方法院发布）"
        elif "检察" in all_text:
            return "典型案例（地方检察院发布）"
        else:
            return "典型案例"
    return "普通案例"

def classify_industry(content):
    """行业（单选）"""
    text = content[:3000]
    scores = {}
    industry_rules = {
        "制造业": ["制造", "生产", "工厂", "材料", "机械", "设备", "零件", "阀门", "磁性材料", "吸波材料", "涂料", "模具", "塑胶", "电子元器件"],
        "IT软件互联网": ["软件", "互联网", "信息技术", "网络技术", "算法", "源代码", "代码", "平台", "科技公司", "数据"],
        "医药化工": ["医药", "药品", "制药", "生物技术", "化学", "化工"],
        "教育培训": ["培训", "教育", "咨询", "认证咨询", "学校"],
        "物流运输": ["物流", "运输", "货运", "快递", "仓储"],
        "金融投资": ["金融", "投资", "银行", "证券", "基金", "保险"],
        "餐饮食品": ["餐饮", "食品", "饮料", "酒", "餐厅"],
        "珠宝工艺品": ["珠宝", "首饰", "工艺品", "玉石"],
        "农业种业": ["农业", "种业", "种植", "养殖", "种子", "农药", "肥料", "林果", "玉米品种"],
        "建筑工程": ["建筑", "施工", "建材", "装饰", "房地产"],
        "商贸零售": ["商贸", "零售", "贸易", "经销", "代理", "批发"],
    }
    for label, keywords in industry_rules.items():
        score = sum(1 for kw in keywords if kw in text)
        if score > 0:
            scores[label] = score
    if scores:
        return max(scores, key=scores.get)
    return "其他"


# ============================================================
# 元数据提取
# ============================================================

def extract_metadata(filepath, content):
    """从文件内容和路径中提取元数据"""
    filename = os.path.basename(filepath)
    dirname = os.path.basename(os.path.dirname(filepath))

    case_type = dirname if dirname in ["刑事", "民事", "行政"] else "待确认"

    # 案号
    case_number = ""
    m = re.search(r'[（(]\d{4}[）)][^,\s。]*号', content[:1000])
    if m:
        case_number = m.group()
    else:
        m = re.search(r'[（(]\d{4}[）)][^,\s。]*号', filename)
        if m:
            case_number = m.group()

    # 法院
    court = ""
    court_patterns = [
        r'审理法院[:：]\s*(.+?)[\n\r]',
        r'(.{2,15}人民法院)',
        r'(.{2,10}中级法院)',
    ]
    for pattern in court_patterns:
        m = re.search(pattern, content[:800])
        if m:
            court = m.group(1).strip()
            break

    # 法院层级
    court_level = ""
    if court:
        if "最高" in court:
            court_level = "最高人民法院"
        elif "高级" in court:
            court_level = "高级人民法院"
        elif "中级" in court:
            court_level = "中级人民法院"
        elif "人民" in court:
            court_level = "基层人民法院"
        else:
            court_level = court
    else:
        court_level = "待确认"

    # 日期
    date = ""
    m = re.search(r'裁判日期[:：]\s*(\d{4}[\.\/\-年]\d{1,2}[\.\/\-月]\d{1,2})', content[:800])
    if m:
        date = m.group(1)
    else:
        m = re.search(r'(\d{4}[\.\/\-年]\d{1,2}[\.\/\-月]\d{1,2})', content[:800])
        if m:
            date = m.group(1)

    return {
        "case_type": case_type,
        "case_number": case_number,
        "court": court,
        "court_level": court_level,
        "date": date,
        "filename": filename,
        "filepath": f"{dirname}/{filename}",
    }


# ============================================================
# 裁判要旨提取（v2: 使用最后一次"本院认为"）
# ============================================================

def extract_summary(content):
    """提取裁判要旨：从最后一次'本院认为'段落提取关键句"""
    reasoning = get_final_reasoning(content)

    if reasoning:
        sentences = re.split(r'[。；]', reasoning)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 15]
        if sentences:
            summary = "。".join(sentences[:3]) + "。"
            summary = summary.replace("\n", " ").strip()
            if len(summary) > 350:
                summary = summary[:350] + "..."
            if len(summary) >= 15:
                return summary

    # fallback: 查找【裁判要旨】、【入选理由】
    for marker in ["【裁判要旨】", "【入选理由】", "【案情介绍】"]:
        idx = content.find(marker)
        if idx >= 0:
            after = content[idx + len(marker):]
            para_end = after.find("\n\n")
            if para_end > 0:
                summary = after[:para_end].strip()
            else:
                summary = after[:200].strip()
            summary = summary.replace("\n", " ").strip()
            if len(summary) >= 15:
                return summary[:350]

    # 最后fallback: 取文件中有意义的段落
    lines = content.split("\n")
    meaningful_lines = [l.strip() for l in lines if len(l.strip()) > 30 and not l.startswith("#") and not l.startswith("---")]
    if meaningful_lines:
        summary = meaningful_lines[0][:200].replace("\n", " ").strip()
        if len(summary) >= 15:
            return summary

    return "待人工补充"


# ============================================================
# 主处理流程
# ============================================================

def process_file(filepath):
    """处理单个案例文件"""
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        return {"error": str(e), "filepath": filepath}

    metadata = extract_metadata(filepath, content)

    return {
        **metadata,
        "secret_type": classify_secret_type(content),
        "carrier": classify_carrier(content),
        "behavior": classify_behavior(content),
        "focus": classify_focus(content),
        "result": classify_result(content, metadata["case_type"]),
        "landmark": classify_landmark(filepath, content),
        "industry": classify_industry(content),
        "summary": extract_summary(content),
    }


def format_entry(data):
    """格式化单个索引条目（不使用markdown粗体，确保grep模式可直接匹配）"""
    lines = []
    title = data.get("case_number") or data.get("filename", "未知")
    lines.append(f"### {title}")
    lines.append(f"- 类型: {data['case_type']}")

    court_display = data.get("court", "") or "待确认"
    if data.get("court_level") and data.get("court_level") != "待确认":
        court_display = f"{court_display}（{data['court_level']}）"
    lines.append(f"- 法院: {court_display}")

    lines.append(f"- 日期: {data.get('date', '待确认')}")
    lines.append(f"- 秘密类型: {data['secret_type']}")
    lines.append(f"- 密点载体: {'、'.join(data['carrier'])}")
    lines.append(f"- 行为类型: {'、'.join(data['behavior'])}")
    lines.append(f"- 争议焦点: {'、'.join(data['focus'])}")
    lines.append(f"- 裁判结果: {data['result']}")
    lines.append(f"- 典型案例级别: {data['landmark']}")
    lines.append(f"- 行业: {data['industry']}")
    lines.append(f"- 文件路径: {data['filepath']}")
    lines.append(f"- 裁判要旨: {data['summary']}")
    lines.append("")
    return "\n".join(lines)


def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    project_dir = os.path.abspath(os.path.join(base_dir, "..", "..", "..", ".."))

    all_files = []
    for subdir in ["刑事", "民事", "行政"]:
        dirpath = os.path.join(project_dir, subdir)
        if os.path.isdir(dirpath):
            all_files.extend(sorted(glob.glob(os.path.join(dirpath, "*.md"))))

    print(f"找到 {len(all_files)} 个案例文件")
    print(f"  刑事: {len([f for f in all_files if '刑事' in f])}")
    print(f"  民事: {len([f for f in all_files if '民事' in f])}")
    print(f"  行政: {len([f for f in all_files if '行政' in f])}")
    print()

    results = []
    errors = []
    for i, filepath in enumerate(all_files):
        data = process_file(filepath)
        if "error" in data:
            errors.append(data)
        else:
            results.append(data)
        if (i + 1) % 50 == 0:
            print(f"  已处理 {i+1}/{len(all_files)}...")

    print(f"\n处理完成: {len(results)} 成功, {len(errors)} 失败")

    print("\n=== 统计 ===")
    print(f"秘密类型: {Counter(r['secret_type'] for r in results).most_common()}")
    print(f"典型案例级别: {Counter(r['landmark'] for r in results).most_common()}")
    print(f"裁判结果: {Counter(r['result'] for r in results).most_common()}")
    print(f"行业: {Counter(r['industry'] for r in results).most_common()}")

    pending_court = sum(1 for r in results if r.get("court_level") == "待确认")
    pending_date = sum(1 for r in results if not r.get("date"))
    pending_result = sum(1 for r in results if r.get("result") == "待确认")
    pending_summary = sum(1 for r in results if r.get("summary") == "待人工补充")
    print(f"\n待人工确认: 法院={pending_court}, 日期={pending_date}, 裁判结果={pending_result}, 裁判要旨={pending_summary}")

    # 生成 case_index.md
    output_path = os.path.join(base_dir, "..", "references", "case_index.md")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("# 商业秘密案例索引\n\n")
        f.write(f"> 共收录 {len(results)} 个案例，按受控词表7个维度标签化。\n")
        f.write(f"> 生成时间：2026-07-22\n\n")
        f.write("---\n\n")

        for case_type in ["刑事", "民事", "行政"]:
            type_results = [r for r in results if r["case_type"] == case_type]
            if not type_results:
                continue
            f.write(f"## {case_type}案件（{len(type_results)}个）\n\n")
            for data in type_results:
                f.write(format_entry(data))
            f.write("---\n\n")

    print(f"\n索引已生成: {output_path}")

    # JSON
    json_path = os.path.join(base_dir, "case_index.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"JSON数据: {json_path}")


if __name__ == "__main__":
    main()
