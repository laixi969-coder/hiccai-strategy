# 一个入口，按问题取用

无需安装其他技能或第三方包。普通业务材料由助手按根目录的 [SKILL.md](../SKILL.md) 分析。脚本处理结构化记录，不猜测自由文本中的事实。以下命令在技能根目录执行，文件路径可换成业务数据。

## 只做一项

原生 JSON 沿用四个专业模块的字段，不用补全另外三项。入口只按这份数据的结构选择计算器。输出默认是可复核的 JSON，加 `--html` 生成离线报告。文件名可以任意更换。

```sh
python3 -B scripts/strategy.py modules/demand/assets/pyramid-b2b.json --html > pyramid.html
python3 -B scripts/strategy.py modules/demand/assets/pairs/pickup.json --html > pickup.html
python3 -B scripts/strategy.py modules/demand/assets/pairs/invitation.json
python3 -B scripts/strategy.py modules/advantage/assets/combination.json --html > advantage.html
python3 -B scripts/strategy.py modules/competition/assets/warehouse.json --html > opportunity.html
python3 -B scripts/strategy.py modules/expression/assets/print.json --html > copy.html
```

- **需求**　[覆盖](../modules/demand/assets/pyramid.json)和[层级](../modules/demand/assets/order.json)的顶层“需求”是列表。[优先级](../modules/demand/assets/priority.json)、[竞争方案](../modules/demand/assets/competition.json)、[互补增长](../modules/demand/assets/growth.json)、[需求演化](../modules/demand/assets/evolution.json)、[需求创造](../modules/demand/assets/creation.json)也走同一入口，仅输出 JSON。竞争方案用于比较预先定义的行动。要从真实选择识别对手，用竞争模块。
- **优势**　输入要有“先守住”。可从[订单线索](../modules/advantage/assets/orders.json)起步。对候选预查每组 100 人是否有机会达标，用 `python3 -B scripts/strategy.py modules/advantage/assets/rental.json --plan 100`。这是理论可达性检查。
- **竞争**　输入要有“选项”。[仓库](../modules/competition/assets/warehouse.json)适合核对已有订单。[饮料](../modules/competition/assets/tea.json)适合分析分组对照、响应和投入。
- **表达**　输入要有“新说法”。[报价](../modules/expression/assets/print.json)展示没有试验时的候选方案。[仓库](../modules/expression/assets/warehouse.json)展示高误读风险。只有顾客理解和改选证据都足够，才建议试用。

专题的附加工具留在对应模块。例如只想比较四组比例，先看[验证办法](../modules/demand/references/validation.md)和 `python3 -B modules/demand/scripts/compare.py --help`。

## 需要两个以上判断

按[统一记录](input.md)填同一场景的“证据”。每次先定要解决的问题，缺哪些阶段就不写哪些。完整分析会报告证据缺口。只需要其中一段时，选择结束位置，最终报告只给这段范围的决定。

```sh
python3 -B scripts/strategy.py assets/tea.json --through advantage --html > edge.html
python3 -B scripts/strategy.py assets/tea.json --through competition --html > growth.html
python3 -B scripts/strategy.py assets/print.json --html > strategy.html
python3 -B scripts/strategy.py assets/tea.json --audit > audit.json
```

`--through demand` 核对共同记录中的目标需求、层级依据与已提交的组合条件。需要完整金字塔时用单项需求输入。至优势为前两项，至竞争为前三项。若前面复用同批竞争选择表，仍会核对原始计数及设计。没有调用竞争决策时不推算竞争收益。需求对照中单列的组合经营仍独立核算。核对优势时若共用表已标明同一行动无法兑现，仍提示暂停承诺。局部报告不可用来批准整项战略。若已知其他材料有失约，单独标明。

非连续问题逐项调用所需方法，再按同一选择核对。例如已有明确优势，只需找对手和做报价时，依次查[竞争指南](../modules/competition/guide.md)和[表达指南](../modules/expression/guide.md)，不为补表编造前两项证据。用户要哪几项就只交付那几项。

`--audit` 只用于统一记录，包含选定范围的输入与判断。原始资料请另存，复核件勿直接对外。重复键、无法区分类型或参数不适用时，入口返回错误。计数缺失或证据不能支持投入时，查看“首个阻断”和“核对问题”。结构有效与业务成立需分开判断。

## 回归检查

在根目录运行 `python3 -B -m unittest discover -s tests` 核对总控和单项入口。四个模块的原生测试分别在各自目录运行同一命令，以免同名测试互相影响。例子见[盲测记录](../tests/blind-review.md)。
