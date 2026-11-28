"""Small explicit conversation policy for the Laifu-only customer pilot."""
import re

SCOPE='LAIFU-PILOT'

DEVICE_SWITCH_MARKERS=('换台','另一台','新设备','换一台','换个设备')

def _plan(question, history):
    previous=(history[-1].get('result') or {}).get('dialogue',{}) if history else {}
    hint=previous.get('device_hint','')
    found=re.search(r'(?<![A-Z])(LFU(?:-N)?|LFH|LFN|LFW|LFM|LFE|LFS|LFG|LFL|LSF|GPH|GP|GT)(?:[- ]?[0-9]+[A-Z]*)?',question.upper())
    if found:hint=found.group().replace(' ','-')
    # Ordinary chat is a real model request, not a failed device identification.
    everyday=(bool(re.search(r"\d\s*[+＋×*/÷=]\s*\d",question)) or question.strip(' 。！？!?') in ['你好','您好','在吗','你是谁'] or any(w in question for w in ['换个话题','聊点别的','翻译一下','讲个笑话']))
    if everyday and not any(w in question for w in ['冲床','型号','报警','设备','故障']):
        return {'intent':'general','resolved_model':'PRESS','device_hint':hint,'basis':'普通聊天，直接交给模型，不使用设备资料作依据'}
    outside=any(w in question for w in ['冷镦','搓丝','攻丝','数控车床','空气净化器','洗衣机','锁螺丝'])
    if outside:
        return {'intent':'out_of_scope','resolved_model':'PRESS','device_hint':hint,'basis':'当前仅支持徕富冲床场景，不根据相似词强行套用',
                'clarification':'这轮测试已收敛到徕富冲床售后。你提到的设备或工序不在当前范围，我不能把冲床资料套用过去。你是要询问徕富冲床，还是另一个设备？'}
    from repair_policy import wiring_request
    if wiring_request(question):
        return {'intent':'wiring','resolved_model':'PRESS','device_hint':hint,
                'basis':'电气接线操作需要匹配实机且经核验的图纸，转人工核对，不生成接法'}
    if any(w in question for w in DEVICE_SWITCH_MARKERS):hint=found.group() if found else ''
    vague=question.strip(' 。！？!?') in ['你好','您好','在吗','设备坏了','机器坏了','帮我看看','不知道型号','不清楚型号']
    if vague and not (previous.get('intent')=='fault' and history):
        return {'intent':'clarify','resolved_model':'PRESS','device_hint':hint,'basis':'信息不足，尚未确认设备',
                'clarification':'我先帮你确认设备：这是徕富冲床吗？能否提供铭牌型号（例如LFU-80），或者上传铭牌/报警屏幕照片？也可以先告诉我最明显的现象。'}
    fault=bool(re.search(r'\bE[0-9]+',question.upper())) or any(w in question for w in ['没反应','没有反应','不能启动','启动不了','开不了机','黑屏','不通电','不启动','报警','故障','不动','不转','异响','卡','过载','过负载','漏油','停不住','连冲','发热','不正常'])
    catalogue=any(w in question for w in ['系列','配置','标配','选配','参数','吨位','行程','什么意思','区别','售后服务','联系方式','电话'])
    tutorial=any(w in question for w in ['教程','视频','黄油','稀油','齿轮油','说明书'])
    purchase_detail=(previous.get('intent')=='purchase' and any(w in question for w in ['新机','二手','标准配置','标配']) and not any(w in question for w in ['有哪些','是什么','介绍','区别','包含什么']))
    pending=previous.get('facts',{}).get('active_request','') if previous.get('intent')=='purchase' else ''
    if not pending and previous.get('intent') in ['general','clarify'] and history and any(w in history[-1]['question'] for w in ['多少钱','报价','价格','想买','购买','预算']):
        pending=history[-1]['question']
    if not fault and (any(w in question for w in ['多少钱','报价','价格','想买','购买','预算']) or purchase_detail or (found and question.strip()==found.group() and pending)):
        return {'intent':'purchase','resolved_model':'PRESS','device_hint':hint,'basis':'购买/价格咨询，沿用型号及未完成问题，不重新开始识别设备'}
    if not fault and not catalogue and not tutorial and hint and found and question.strip()==found.group():
        resume=previous.get('intent','general')
        if resume in ['clarify','out_of_scope']:resume='general'
        return {'intent':resume,'resolved_model':'LAIFU-CATALOG' if resume=='catalogue' else 'PRESS','device_hint':hint,'basis':'用户补充型号，沿用之前的问题交给模型，不重新启动模板'}
    intent='fault' if fault else 'catalogue' if catalogue else 'tutorial' if tutorial else previous.get('intent','clarify')
    if intent=='clarify':
        return {'intent':'general','resolved_model':'PRESS','device_hint':hint,'basis':'未命中设备规则，交给模型理解当前问题，不返回固定模板'}
    return {'intent':intent,'resolved_model':'LAIFU-CATALOG' if intent=='catalogue' else 'PRESS','device_hint':hint,
            'basis':'按客户文字和对话背景初步分流；不是确认实机型号或故障结论'}


def suggestions(dialogue, evidence):
    if dialogue['intent']=='wiring':
        return [{'label':'联系人工售后','question':'请转人工，核对这台设备的电气接线资料。','action':'send'},
                {'label':'补充已有铭牌或图号','question':'我手头已有的铭牌信息／厂家图号是：','action':'fill'}]
    if dialogue.get('facts',{}).get('request_status')=='resolved':
        return [{'label':'问题再次出现','question':'刚才的问题又出现了。','action':'send'},{'label':'咨询其他问题','question':'我还有一个问题：','action':'fill'}]
    if dialogue['intent']=='purchase' and dialogue.get('facts',{}).get('purchase_condition'):
        return [{'label':'补充购机需求','question':'购机需求补充：','action':'fill'},{'label':'联系商家报价','question':'请转人工，联系商家报价。','action':'send'}]
    if dialogue['intent']=='purchase':return [{'label':'买新机','question':'我想买新机。','action':'send'},{'label':'了解二手机','question':'我想了解二手机。','action':'send'}]
    if dialogue['intent']=='general':return [{'label':'咨询设备问题','question':'设备出现的问题是：','action':'fill'}]
    if dialogue['intent']=='out_of_scope':return [{'label':'查询徕富冲床系列','question':'徕富有哪些冲床系列？','action':'send'}]
    if dialogue['intent']=='clarify':return [
        {'label':'我来提供铭牌型号','question':'设备铭牌上的型号是：','action':'fill'},
        {'label':'我不知道型号','question':'不知道型号，应该先看哪里？','action':'send'},
        {'label':'查询徕富系列','question':'徕富有哪些冲床系列？','action':'send'}]
    items=[{'label':'补充型号或报警文字','question':'型号是：；屏幕显示：','action':'fill'}]
    items.append({'label':'补充检查结果','question':'我已经检查了：；观察结果是：','action':'fill'})
    items.append({'label':'查看官方教程入口','question':('关于'+dialogue['device_hint']+'的' if dialogue.get('device_hint') else '')+'官方售后教程有哪些？','action':'send'})
    return items


def plan(question,history):
    """Persist observations as slots; unknown model is valid, never a gate."""
    history=active_history(question,history)
    previous=(history[-1].get('result') or {}).get('dialogue',{}) if history else {}
    reset=any(w in question for w in DEVICE_SWITCH_MARKERS)
    facts={} if reset else dict(previous.get('facts',{}))
    unknown=bool(re.search(r'(不知道|不清楚|不确定|找不到|没有).{0,6}型号|型号.{0,6}(不知道|不清楚|不确定)',question))
    if unknown:
        facts['model_status']='unknown'
        facts.pop('device_model',None)
    d=_plan(question,[] if reset else history)
    # Explicit resumption restores the saved business topic after small talk.
    if d['intent']=='general' and any(w in question for w in ['回到刚才','继续刚才','接着刚才','继续购机','继续买机器']):
        topic=facts.get('topic')
        if topic in ['purchase','fault','wiring','catalogue','tutorial']:
            d.update(intent=topic,resolved_model='LAIFU-CATALOG' if topic=='catalogue' else 'PRESS')
    resolution=any(w in question for w in ['已经解决','问题解决了','故障排除了','修好了'])
    negated=bool(re.search(r'还没|未解决|没解决|没修好|未修好|不是.{0,8}(解决|修好|排除)|没有.{0,6}(解决|修好|排除)',question))
    hypothetical=bool(re.search(r'如果|假如|要是|是否|修好.{0,12}[吗么？?]|解决.{0,12}[吗么？?]',question))
    if resolution and not negated and not hypothetical:
        facts['request_status']='resolved'
        d.update(intent='general',resolved_model='PRESS')
    elif (d['intent']=='fault' or facts.get('topic')=='fault') and (negated or any(w in question for w in ['还没解决','仍未解决','还是不行','又出现','报警','漏油','不启动'])):
        facts['request_status']='open'
        d.update(intent='fault',resolved_model='PRESS')

    if d.get('device_hint') and not unknown:
        facts['model_status']='provided';facts['device_model']=d['device_hint']
    if d['intent']=='purchase' and any(w in question for w in ['多少钱','报价','价格','想买','购买','预算']):
        facts['active_request']=question[:700];facts['topic']='purchase'
    elif d['intent']=='purchase' and not facts.get('active_request'):
        facts['active_request']=next((h['question'][:700] for h in reversed(history) if any(w in h['question'] for w in ['多少钱','报价','价格','想买','购买','预算'])), '')
        facts['topic']='purchase'
    elif d['intent']=='fault':facts['topic']='fault'
    elif d['intent']=='wiring':
        from repair_policy import wiring_request
        facts['topic']='wiring'
        if wiring_request(question):facts['wiring_request']=question[:700]
    elif d['intent']=='catalogue':facts['topic']='catalogue'
    if d['intent']=='fault' and any(w in question for w in ['没反应','没有反应','报警','故障','不动','不启动','不转','漏油','异响']):facts['symptom']=question[:500]
    if any(w in question for w in ['已经','检查过','正常','换过','换了','不是','没有','说错','更正']):facts['last_observation']=question[:500]
    if d['intent']=='fault' and not hypothetical:
        # Persist only customer reports, never inferred results of our questions.
        # Keep corrections in order so the model can supersede an older report.
        observation={'text':question[:300],
                     'kind':'correction' if any(w in question for w in ['说错','更正','纠正','其实','判断错']) else 'reported'}
        log=list(facts.get('observation_log',[]))
        if not log or log[-1]!=observation:log.append(observation)
        facts['observation_log']=log[-12:]
    if d['intent']=='purchase':
        if '新机' in question:facts['purchase_condition']='new'
        elif '二手' in question:facts['purchase_condition']='used'
    if unknown:d['device_hint']=''
    d['facts']=facts
    if unknown and d['intent']=='clarify':
        if facts.get('symptom'):
            d.update(intent='fault',resolved_model='PRESS');d.pop('clarification',None)
        else:d['clarification']='不知道型号也可以先咨询。请先说最明显的现象：屏幕有没有亮、主电机有没有声音，还是电机在转但滑块不动？'
    return d


def active_history(question,history):
    """Keep visible transcript intact, but cut model context at device switches."""
    markers=DEVICE_SWITCH_MARKERS
    if any(w in question for w in markers):return []
    for i in range(len(history)-1,-1,-1):
        if any(w in history[i]['question'] for w in markers):return history[i:]
    return history
