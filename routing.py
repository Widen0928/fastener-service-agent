"""Transparent rule routing; tool selection in Agent mode is still model-driven."""
def route(question):
    groups=[("ticket","报修与工单",["报修","工单","维修申请"],"prepare_ticket"),
            ("term","术语解释",["什么意思","是什么","区别","术语"],"search_manual"),
            ("fault","故障排查",["故障","报警","不动","异常","断","裂","卡","怎么办","怎么查"],"get_diagnostic_guide"),
            ("service","售后服务",["售后","联系","保修","电话"],"search_manual")]
    for key,label,words,tool in groups:
        if any(w in question for w in words): return {"category":key,"label":label,"recommended_tool":tool,"basis":"关键词规则，非模型推理结论"}
    return {"category":"knowledge","label":"资料查询","recommended_tool":"search_manual","basis":"默认资料查询"}

def guide(model,issue_id):
    from knowledge import BY_ID
    issue=BY_ID.get(issue_id)
    if not issue or issue["model"]!=model: return {"error":"主题不存在或不属于当前设备类别"}
    return {k:issue[k] for k in ["id","title","questions","steps","source_url","evidence_status","kind","scope"]}
