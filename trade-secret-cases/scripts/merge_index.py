#!/usr/bin/env python3
"""
合并处理结果回主索引：
1. 从原索引移除84个"待确认"条目
2. 添加新的194个汇编子案例 + 37个非标案例（补全后）
3. 4个分析文章移入参考资料
4. 重新生成case_index.md和case_index.json
"""

import json
import os
import re
from collections import Counter

PROJECT_DIR = '/Users/inkyle/Desktop/商业秘密案例汇总V2'
SKILL_DIR = os.path.join(PROJECT_DIR, '.workbuddy/skills/trade-secret-cases')

# Load original index
with open(os.path.join(SKILL_DIR, 'scripts', 'case_index.json'), 'r') as f:
    original = json.load(f)

# Load processed pending
with open(os.path.join(SKILL_DIR, 'scripts', 'pending_processed.json'), 'r') as f:
    processed = json.load(f)

# Remove original "待确认" entries
confirmed = [d for d in original if d['result'] != '待确认']
removed = [d for d in original if d['result'] == '待确认']
print(f"原始索引: {len(original)}个 (确认: {len(confirmed)}, 待确认移除: {len(removed)})")

# Get processed entries
comp_entries = processed['compilation_entries']
nonstd_entries = processed['nonstandard_entries']
analysis_entries = processed['analysis_entries']

# Filter out non-trade-secret cases from compilation entries
def is_ts_case(e):
    title = e.get('case_name', '') + ' ' + e.get('title', '')
    if any(kw in title for kw in ['著作权', '商标', '假冒注册商标', '专利权权属', '假冒专利']):
        if not any(kw in title for kw in ['商业秘密', '技术秘密', '经营秘密']):
            return False
    # Check if summary or section has trade secret content
    text = title + ' ' + e.get('summary', '')
    if not any(kw in text for kw in ['商业秘密', '技术秘密', '经营秘密']):
        return False
    return True

comp_filtered = [e for e in comp_entries if is_ts_case(e)]
comp_removed = [e for e in comp_entries if not is_ts_case(e)]
print(f"汇编子案例: {len(comp_entries)} → 过滤后: {len(comp_filtered)} (移除非商业秘密: {len(comp_removed)})")
for e in comp_removed:
    print(f"  移除: {e.get('case_name', '')[:50]}")

# Clean up compilation entries for merging
for e in comp_filtered:
    # Ensure all required fields exist
    if 'court_level' not in e:
        e['court_level'] = '待确认'
    # Build display title
    if e.get('case_number'):
        e['display_title'] = e['case_number']
    else:
        e['display_title'] = e.get('case_name', e.get('title', '未知'))
    # Add compilation source info to summary if typical_significance exists
    sig = e.get('typical_significance', '')
    if sig:
        e['summary_with_sig'] = f"{e.get('summary', '')}【典型意义】{sig}"

# Clean up nonstandard entries
for e in nonstd_entries:
    if 'court_level' not in e:
        e['court_level'] = '待确认'
    e['display_title'] = e.get('case_number', e.get('title', e.get('filename', '未知')))

# Merge: confirmed + compilation sub-cases + nonstandard (but not analysis articles)
merged = confirmed + comp_filtered + nonstd_entries

# Sort by type then by case number
type_order = {'刑事': 0, '民事': 1, '行政': 2}
merged.sort(key=lambda d: (type_order.get(d.get('case_type', ''), 3), d.get('case_number', '') or 'zzz'))

print(f"\n合并后总条目: {len(merged)}")
print(f"  原确认案例: {len(confirmed)}")
print(f"  汇编子案例: {len(comp_filtered)}")
print(f"  非标案例: {len(nonstd_entries)}")
print(f"  分析文章(移出): {len(analysis_entries)}")

# Stats
print("\n=== 合并后裁判结果分布 ===")
for r, c in Counter(d['result'] for d in merged).most_common():
    print(f"  {r}: {c}")

print("\n=== 合并后秘密类型分布 ===")
for r, c in Counter(d.get('secret_type', '待确认') for d in merged).most_common():
    print(f"  {r}: {c}")

# Save merged JSON
merged_path = os.path.join(SKILL_DIR, 'scripts', 'case_index.json')
with open(merged_path, 'w', encoding='utf-8') as f:
    json.dump(merged, f, ensure_ascii=False, indent=2)
print(f"\nJSON已保存: {merged_path}")

# ============================================================
# Regenerate case_index.md
# ============================================================

def format_entry(d):
    """Format a single index entry"""
    lines = []
    title = d.get('display_title') or d.get('case_number') or d.get('filename', '未知')
    
    # For compilation sub-cases, add source
    if d.get('is_compilation_subcase'):
        source = d.get('source_article', '').replace('.md', '')
        if d.get('case_name') and d.get('case_name') != title:
            title = f"{title}（{d['case_name'][:40]}）"
    
    lines.append(f"### {title}")
    lines.append(f"- 类型: {d.get('case_type', '待确认')}")
    
    court = d.get('court', '') or '待确认'
    court_level = d.get('court_level', '')
    if court_level and court_level != '待确认' and court != '待确认':
        court = f"{court}（{court_level}）"
    lines.append(f"- 法院: {court}")
    lines.append(f"- 日期: {d.get('date', '待确认')}")
    lines.append(f"- 秘密类型: {d.get('secret_type', '待确认')}")
    lines.append(f"- 密点载体: {'、'.join(d.get('carrier', ['待确认']))}")
    lines.append(f"- 行为类型: {'、'.join(d.get('behavior', ['待确认']))}")
    lines.append(f"- 争议焦点: {'、'.join(d.get('focus', ['待确认']))}")
    lines.append(f"- 裁判结果: {d.get('result', '待确认')}")
    lines.append(f"- 典型案例级别: {d.get('landmark', '普通案例')}")
    lines.append(f"- 行业: {d.get('industry', '其他')}")
    lines.append(f"- 文件路径: {d.get('filepath', '')}")
    
    summary = d.get('summary', '待确认')
    if summary and summary != '待确认':
        lines.append(f"- 裁判要旨: {summary}")
    else:
        lines.append("- 裁判要旨: 待确认")
    
    # Add typical significance for compilation sub-cases
    sig = d.get('typical_significance', '')
    if sig:
        lines.append(f"- 典型意义: {sig}")
    
    lines.append("")
    return '\n'.join(lines)

# Generate markdown
md_lines = ["# 商业秘密案例索引\n"]
md_lines.append(f"共 {len(merged)} 个案例条目（含汇编拆分子案例）\n")

# Add stats
md_lines.append("## 统计概览\n")
md_lines.append(f"- 总案例数: {len(merged)}")
md_lines.append(f"- 刑事: {len([d for d in merged if d.get('case_type') == '刑事'])}")
md_lines.append(f"- 民事: {len([d for d in merged if d.get('case_type') == '民事'])}")
md_lines.append(f"- 行政: {len([d for d in merged if d.get('case_type') == '行政'])}")
md_lines.append(f"- 典型案例: {len([d for d in merged if '典型' in d.get('landmark', '') or '指导' in d.get('landmark', '')])}")
md_lines.append("")

# Group by type
for case_type in ['刑事', '民事', '行政']:
    type_entries = [d for d in merged if d.get('case_type') == case_type]
    md_lines.append(f"\n---\n\n## {case_type}案件（{len(type_entries)}个）\n")
    for d in type_entries:
        md_lines.append(format_entry(d))

# Write markdown
md_path = os.path.join(SKILL_DIR, 'references', 'case_index.md')
with open(md_path, 'w', encoding='utf-8') as f:
    f.write('\n'.join(md_lines))
print(f"Markdown已保存: {md_path}")

# ============================================================
# Save analysis articles as reference
# ============================================================

ref_lines = ["# 法律分析/评析文章（参考资料）\n"]
ref_lines.append("以下文章非裁判文书，但引用案例论证法律观点，可作为专题检索的参考资料。\n")
for e in analysis_entries:
    ref_lines.append(f"### {e.get('filename', '').replace('.md', '')}")
    ref_lines.append(f"- 类型: {e.get('case_type', '')}")
    ref_lines.append(f"- 文件路径: {e.get('filepath', '')}")
    # Try to extract the main topic
    content = ""
    filepath = os.path.join(PROJECT_DIR, e['filepath'])
    if os.path.exists(filepath):
        with open(filepath, 'r') as f:
            content = f.read()[:500]
    if content:
        ref_lines.append(f"- 内容摘要: {content[:200].replace(chr(10), ' ')}")
    ref_lines.append("")

ref_path = os.path.join(SKILL_DIR, 'references', 'analysis_articles.md')
with open(ref_path, 'w', encoding='utf-8') as f:
    f.write('\n'.join(ref_lines))
print(f"分析文章参考已保存: {ref_path}")

# ============================================================
# Final summary
# ============================================================

print(f"\n=== 最终汇总 ===")
print(f"案例索引总条目: {len(merged)}")
print(f"  刑事: {len([d for d in merged if d.get('case_type') == '刑事'])}")
print(f"  民事: {len([d for d in merged if d.get('case_type') == '民事'])}")
print(f"  行政: {len([d for d in merged if d.get('case_type') == '行政'])}")
print(f"分析文章: {len(analysis_entries)}（移入参考资料）")
print(f"仍待确认: {len([d for d in merged if d.get('result') == '待确认'])}")
