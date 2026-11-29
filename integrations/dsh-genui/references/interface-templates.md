# 界面模板（按需读取）

主文件只保留规则与边界。真正要输出界面时，再读这一段并照抄对应模板。

## 首页总览

```dsh-ui
{"title":"工业工具台","gap":14,"items":[{"type":"row","gap":12,"items":[{"type":"card","flat":true,"title":"制图诊断","items":[{"type":"text","size":"body","content":"60 条错误知识，30 项看图清单，GB / ISO / ASME 对照"},{"type":"button","label":"打开清单","action":"open-drawing","tone":"primary"}]},{"type":"card","flat":true,"title":"振动诊断","items":[{"type":"text","size":"body","content":"包络谱、特征频率、15 条实测记录"},{"type":"button","label":"开始诊断","action":"open-vibration","tone":"primary"}]},{"type":"card","flat":true,"title":"Skill 审计","items":[{"type":"text","size":"body","content":"frontmatter、引用、凭据、体积"},{"type":"button","label":"审计目录","action":"open-audit","tone":"primary"}]}]}]}
```

## 制图清单表单

```dsh-ui
{"panel":true,"title":"看图清单","items":[{"type":"callout","tone":"info","content":"只填事实，不填结论。看清不足 18 项时不下判定。"},{"type":"segmented-control","label":"肋板纵向剖切画了剖面线","options":["是","否","未看"],"id":"ribs_hatched"},{"type":"segmented-control","label":"半剖视图用波浪线分界","options":["是","否","未看"],"id":"half_section_wavy"},{"type":"segmented-control","label":"尺寸数字被图线穿过","options":["是","否","未看"],"id":"dim_text_crossed"},{"type":"submit","label":"判定这张图","action":"judge-drawing","groups":["ribs_hatched","half_section_wavy","dim_text_crossed"]}]}
```

## 振动参数表单

```dsh-ui
{"panel":true,"title":"振动诊断","items":[{"type":"row","gap":12,"items":[{"type":"select","label":"轴承","options":["6205 驱动端","6203 风扇端"],"id":"bearing"},{"type":"input","label":"转速 rpm","inputType":"number","value":"1797","id":"rpm"},{"type":"input","label":"采样率 Hz","inputType":"number","value":"12000","id":"fs"}]},{"type":"textarea","label":"CSV 数据","placeholder":"每行一个幅值，或粘贴整份 CSV","rows":6,"id":"csv"},{"type":"submit","label":"诊断并画包络谱","action":"run-vibration","groups":["csv"]}]}
```

## 审计目录表单

```dsh-ui
{"panel":true,"title":"Skill 审计","items":[{"type":"input","label":"Skill 目录绝对路径","placeholder":"C:/.../my-skill","id":"audit_path"},{"type":"submit","label":"开始审计","action":"run-audit","groups":["audit_path"]}]}
```
