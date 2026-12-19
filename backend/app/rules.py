"""规则库：全部规则采用提示词方式，由大模型完成审查判断。

规则提示词保存在 SQLite 的 rules 表中，RULES 为默认规则（首次自动写入数据库，
也可在「规则维护」中恢复默认）。每条规则包含：
- rule_id / name / category：规则标识与分类
- prompt：送给大模型的审查提示词
- material：送审材料形态：sections（指定章节正文）| outline（章节清单）| full（全文）
- sections：material 为 sections 时送审的章节号
- section_no：默认定位章节（模型返回 section_no 时以模型结果为准）

模型统一返回：
{"verdict","evidence","section_no","message","suggestion","confidence","need_human"}
verdict 取值：pass（符合）/ fail（不符合）/ warn（需人工复核）/ na（不适用）
"""
from . import db

OUTPUT_RULE = """
请只输出合法 JSON，不要输出任何解释文字或 markdown 代码块，格式如下：
{"verdict":"pass|fail|warn|na","evidence":"逐字摘录的原文，无证据时留空","section_no":"定位章节号，如 01，无法定位留空","message":"一句话结论","suggestion":"整改建议，符合时留空","confidence":0.9,"need_human":false}
其中 verdict 取值：pass=符合，fail=不符合，warn=需人工复核，na=不适用；need_human 表示该结论是否必须人工复核。"""


def _prompt(text: str) -> str:
    return text.strip() + "\n" + OUTPUT_RULE.strip()


PROMPT_SECTION_COMPLETE = _prompt("""
请根据提供的「已识别章节清单」，判断申报文档是否包含规则要求的全部必填章节：
00 封面与基本信息表、01 游戏基本信息、02 游戏概述与核心玩法、03 世界观、剧情与文案、04 美术与音效、05 数值与商业化、06 未成年人保护与防沉迷、07 技术与运营方案、08 内容自审与合规声明、09 附件清单、10 审读记录。

判定标准：
1. 清单中缺少任一必填章节号，判 fail，message 列出全部缺失的章节号与名称，suggestion 提示按规则第 2.2 节补齐，section_no 留空。
2. 章节号齐全，但某章节标题与要求明显不符，判 warn 并说明，need_human 为 true。
3. 全部必填章节齐全判 pass，message 写「00～10 章节齐全」。
4. 只依据清单中列出的章节判断，不得臆测未列出的章节。
""")

PROMPT_REQUIRED_FIELDS = _prompt("""
请检查申报文档第 01 章（可结合第 00 章）是否完整填写以下必填要素，并给出明确取值：
1. 版号
2. 游戏类型
3. 付费模式
4. 适龄提示

判定标准：
1. 任一要素完全缺失，或只有字段名没有具体取值，判 fail，message 列出缺失的要素，evidence 摘录相关原文（无原文时留空）。
2. 四项齐全且有明确取值，判 pass，evidence 摘录其中一项原文。
3. 出现相关表述但无法确认是否为有效取值，判 warn，need_human 为 true。
4. section_no 固定填 01。
""")

PROMPT_NAME_DIGITS = _prompt("""
请检查第 00 章中的游戏正式名称（主名称）是否包含阿拉伯数字（0～9）。

判定标准：
1. 游戏名称中含任一阿拉伯数字，判 fail，evidence 逐字摘录游戏名称原文，message 说明名称含阿拉伯数字、违反命名规范 N-11，suggestion 建议将序号信息改为副标题或版本字段体现，section_no 填 00。
2. 游戏名称不含阿拉伯数字，判 pass，evidence 摘录名称原文，section_no 填 00。
3. 无法识别游戏名称，判 warn，need_human 为 true，suggestion 提示在第 00 章以「游戏名称：xxx」格式填写。
4. 只判断「游戏名称」本身：版本号、日期、金额、章节编号中的数字不算；中文数字（如「三」「二」）不算阿拉伯数字。
""")

PROMPT_REDLINE = _prompt("""
请检查申报文档全文中是否出现法律禁止内容或红线表述，逐项核查：赌博、博彩、赌场、下注、赔率、兑换现金、提现、色情、淫秽、毒品、冰毒、邪教，以及宣扬暴力、教唆犯罪、危害国家安全、破坏民族团结、宣扬迷信等内容。

判定标准：
1. 原文在肯定语境中明确出现上述内容或同类禁止内容的，判 fail，evidence 必须逐字摘录命中片段，section_no 填写命中内容所在章节号，message 列出命中项，suggestion 建议删除或改写相关表述。
2. 否定或声明性表述（如「不含赌博内容」「禁止色情」「无提现功能」）不构成命中，不得判 fail。
3. 游戏机制中涉及真实货币与虚拟货币双向兑换、下注、赔率、提现的，判 fail。
4. 未发现命中内容判 pass，evidence 留空。
5. 若原文过长被截断、无法确认是否覆盖全文，判 warn 并说明，need_human 为 true。
""")

PROMPT_EMPTY_SECTION = _prompt("""
请检查各章节是否存在内容为空、内容过短或仅一句话概括的情况。送审材料为「已识别章节清单」，每条包含章节号、标题、正文字数及开头预览。

判定标准：
1. 某章节正文少于 10 个字符，或仅有标题、占位符（如「略」「待补充」「见附件」），判 fail，message 列出问题章节，section_no 填第一个问题章节号，suggestion 提示补写实质内容。
2. 章节有内容但明显只有一句话、未展开实质说明，判 warn，need_human 为 true。
3. 各章节均有实质内容判 pass。
4. 只依据提供的章节字数与预览判断，不得臆测章节内容。
""")

PROMPT_ENUM = _prompt("""
请检查第 01 章填写的枚举字段取值是否合法，必须严格属于以下字典：
- 游戏类型（主类型）：角色扮演（RPG）、动作（ACT）、射击（STG/FPS）、策略（SLG）、卡牌（CCG/TCG）、模拟经营（SIM）、体育竞技（SPT）、休闲益智（PUZ/CAS）、音乐舞蹈（MUG）、冒险解谜（AVG）、沙盒与生存、棋牌（BOARD）、其他
- 游戏类别（平台）：电脑、移动、游戏机、其他（选「游戏机」须注明具体机型）
- 运营模式：自主运营、联合运营、独家代理
- 付费模式：买断制、免费+内购、订阅制、广告变现、混合
- 适龄提示：8+、12+、16+
- 联网方式：纯单机、弱联网、强联网

判定标准：
1. 某字段出现字典外的取值或自定义表述，判 fail，evidence 逐字摘录该字段原文，message 说明字段名与非法取值，suggestion 给出合法可选值，section_no 填 01。
2. 字段未填写不在本条判定范围（由必填要素规则负责），忽略即可。
3. 已填写字段的取值全部合法，判 pass，message 写「枚举值合法」。
4. 无法确定某字段填写的是哪个字典项时，判 warn，need_human 为 true。
""")

PROMPT_SENSITIVE = _prompt("""
请判断该游戏的「敏感题材说明」是否充分，逐项给出结论。

需逐项判断的 7 类敏感题材：
1. 真实历史题材（朝代、战争、历史人物）
2. 真实地域、真实城市与地标
3. 宗教建筑、宗教音乐、宗教节日作为背景元素
4. 军事、警务、执法题材
5. 末日、瘟疫、生存类题材
6. 涉及赌博的非玩法元素（如棋牌类休闲玩法）
7. 恐怖、惊悚元素

判定标准：
1. 材料涉及上述任一题材但未在第 03 章单列「敏感题材说明」的，判 fail，指出涉及哪一类，evidence 摘录剧情中的相关原文，section_no 填 03。
2. 有说明但只有空话（如「已做合规处理」「已调整」）而未说明具体做法的，判 fail。
3. 说明中必须包含：涉及什么内容、原作表现、具体处理方式、处理后的结果。四项缺一即判 fail。
4. 材料完全不涉及上述 7 类题材时，判 na。
5. 不能把「本游戏不涉及敏感内容」当作充分说明：如果剧情梗概中出现真实国家、军队、宗教元素，该声明就是空话，应判 fail。
""")

PROMPT_PROBABILITY = _prompt("""
请判断该游戏的随机抽取规则说明是否清晰、可核验。

判定标准：
1. 必须给出具体概率数值（如 3%）；使用「概率提升」「更容易获得」「大幅提升」等模糊表述的，判 fail，evidence 摘录该模糊表述，suggestion 提示给出具体概率数值、保底规则与公示位置。
2. 必须说明保底规则（多少次必得、保底内容是什么）；只写「设有保底」而未写具体规则的，判 fail。
3. 必须说明公示位置（游戏内哪个页面、是否在官方网站公示）；未说明的，判 fail。
4. 概率数值前后不一致（如第 05 章写 3%、公示文案写 5%）的，判 fail 并摘录两处原文。
5. 不含随机抽取的游戏，判 na，message 写「未涉及随机抽取」。
6. 说明完整清晰判 pass。
""")

PROMPT_ANTIDOTE = _prompt("""
请判断该游戏的未成年人保护与防沉迷说明是否实质充分。送审材料包含第 01 章（用于确认联网方式）与第 06 章全文。

第一步，根据第 01 章的联网方式确定适用哪一套要求：
- 若联网方式为「弱联网」或「强联网」：须说明实名注册、时段时长控制、付费限制、游客模式四项，并提供对应截图说明。
- 若联网方式为「纯单机」：须在本章单独说明是否需联网、是否实名、付费模式、未成年人相关风险四项。
- 无法确认联网方式时，判 warn，need_human 为 true。

第二步，逐项判断是否实质充分：
1. 只写「已按要求设置防沉迷系统」而未说明具体机制的，判 fail。
2. 未说明具体时段与时长（如仅写「限制游玩时间」）的，判 fail。
3. 付费限制未写明分年龄段限额数值的，判 fail。
4. 声称不提供游客模式但材料中出现「游客登录」字样的，判 fail 并摘录两处原文。
5. 含联网激活、云存档、在线对战等任一联网能力但按「纯单机」申报的，判 fail。
6. 适用四项均实质说明完整，判 pass；仅缺其中一项且无法确认是否适用的，判 warn，need_human 为 true。
""")

PROMPT_SELF_REVIEW = _prompt("""
请检查该游戏的内容自审报告是否存在前后矛盾，逐项给出结论。送审材料包含第 03、04、05 章与第 08 章。

需检查的矛盾类型：
1. 风险点写「存在」，整改结果却写「不涉及」
2. 整改措施写「已删除」，但其他章节仍描述该内容存在
3. 多条问题共用一句相同的整改措施（复制粘贴，未针对具体问题）
4. 整改结果只写「已整改」而未说明整改后的实际表现
5. 自审结论称「无问题」，但问题清单中列有风险点
6. 未逐条列出自审问题清单，只以一句话概括

判定标准：
1. 发现任一矛盾或缺少问题清单，判 fail，evidence 摘录冲突或问题原文，message 说明具体矛盾点，suggestion 提示逐条对应整改措施与整改后的实际表现。
2. 整改结果只写「已整改」但未说明整改后表现，判 fail。
3. 全部条目均为「不涉及」而未做实质说明的，判 warn，need_human 为 true。
4. 问题清单与整改结果一一对应、无矛盾，判 pass。
""")

PROMPT_CONTRADICTION = _prompt("""
请检查以下各章对同一事项的描述是否互相矛盾。送审材料包含第 00、01、05、06、07、08 章。

需交叉比对的事项：
1. 付费模式：第 01 章、第 05 章、第 06 章的描述是否一致
2. 联网方式：第 01 章与第 06 章、第 07 章是否一致（含云存档、在线对战、联网激活、在线匹配等能力却申报「纯单机」的，视为矛盾）
3. 适龄提示：第 01 章与第 06 章、第 08 章是否一致
4. 游戏名称：各章出现是否为同一写法
5. 随机抽取：第 01 章「是否含随机抽取」与第 05 章是否一致
6. 版本号：第 01 章与第 08 章、附件说明是否一致

判定标准：
1. 发现任一事项前后不一致，判 fail，evidence 摘录两处冲突原文，message 说明矛盾事项，section_no 填矛盾涉及章节号，suggestion 提示统一表述。
2. 某项在某章未提及，不算矛盾，忽略即可。
3. 描述详略不同但意思一致的，不算矛盾。
4. 各事项描述一致，判 pass。
""")

RULES = [
    dict(rule_id="V-002", name="章节完整性", category="结构", kind="semantic",
         material="outline", section_no="",
         prompt=PROMPT_SECTION_COMPLETE),
    dict(rule_id="V-001", name="必填要素齐全", category="结构", kind="semantic",
         material="sections", sections=["00", "01"], section_no="01",
         prompt=PROMPT_REQUIRED_FIELDS),
    dict(rule_id="V-025", name="名称含阿拉伯数字", category="命名", kind="semantic",
         material="sections", sections=["00"], section_no="00",
         prompt=PROMPT_NAME_DIGITS),
    dict(rule_id="V-017", name="红线词库命中", category="内容", kind="semantic",
         material="full", section_no="",
         prompt=PROMPT_REDLINE),
    dict(rule_id="V-019", name="章节内容完整性", category="结构", kind="semantic",
         material="outline", section_no="",
         prompt=PROMPT_EMPTY_SECTION),
    dict(rule_id="V-013", name="枚举值合法性", category="命名", kind="semantic",
         material="sections", sections=["01"], section_no="01",
         prompt=PROMPT_ENUM),
    dict(rule_id="L-03", name="敏感题材说明充分性", category="内容", kind="semantic",
         material="sections", sections=["03"], section_no="03",
         prompt=PROMPT_SENSITIVE),
    dict(rule_id="L-06", name="概率公示清晰度", category="商业化", kind="semantic",
         material="sections", sections=["05"], section_no="05",
         prompt=PROMPT_PROBABILITY),
    dict(rule_id="L-08", name="防沉迷说明实质充分", category="未成年人", kind="semantic",
         material="sections", sections=["01", "06"], section_no="06",
         prompt=PROMPT_ANTIDOTE),
    dict(rule_id="L-09", name="自审清单与整改自洽", category="自洽性", kind="semantic",
         material="sections", sections=["03", "04", "05", "08"], section_no="08",
         prompt=PROMPT_SELF_REVIEW),
    dict(rule_id="L-13", name="文档内部表述矛盾", category="自洽性", kind="semantic",
         material="sections", sections=["00", "01", "05", "06", "07", "08"], section_no="01",
         prompt=PROMPT_CONTRADICTION),
]

DEFAULTS = {r["rule_id"]: r for r in RULES}


def _row_to_rule(row) -> dict:
    return {
        "rule_id": row["rule_id"],
        "name": row["name"],
        "category": row["category"],
        "kind": row["kind"],
        "material": row["material"],
        "sections": [s for s in (row["sections"] or "").split(",") if s],
        "section_no": row["section_no"],
        "prompt": row["prompt"],
        "updated_at": row["updated_at"],
    }


def _sync_defaults():
    """把默认规则写入数据库；已存在的规则不覆盖，保留维护后的提示词。"""
    for r in RULES:
        db.execute(
            "INSERT OR IGNORE INTO rules(rule_id,name,category,kind,material,sections,section_no,prompt) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (r["rule_id"], r["name"], r["category"], r["kind"], r["material"],
             ",".join(r.get("sections") or []), r.get("section_no", ""), r["prompt"]),
        )


def load_rules() -> list:
    _sync_defaults()
    return [_row_to_rule(r) for r in db.query("SELECT * FROM rules ORDER BY id")]


def get_rule(rule_id: str):
    _sync_defaults()
    row = db.one("SELECT * FROM rules WHERE rule_id=?", (rule_id,))
    return _row_to_rule(row) if row else None


def update_prompt(rule_id: str, prompt: str):
    _sync_defaults()
    cur = db.execute(
        "UPDATE rules SET prompt=?, updated_at=datetime('now','localtime') WHERE rule_id=?",
        (prompt, rule_id),
    )
    if cur.rowcount == 0:
        return None
    return get_rule(rule_id)


def reset_prompt(rule_id: str):
    default = DEFAULTS.get(rule_id)
    if not default:
        return None
    return update_prompt(rule_id, default["prompt"])
