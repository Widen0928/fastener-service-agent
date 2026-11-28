"""Evidence boundaries for electrical work and incremental repair conversations."""
import os
import re


REPAIR_PROMPT = (
    '维修对话先使用会话状态中的 observation_log：它按时间保留用户报告的观察和检查结果，'
    '不是已经验证的故障原因；kind=correction 的最新纠正优先于旧描述。'
    '历史助手提问、建议或假设不等于客户已经做过检查，不据此排除故障。'
    '依次说明已知观察、当前仍不能确定什么，再只提出一项有依据的外部观察或一个区分问题；'
    '不要重复已经回答的问题，不一次列出长串维修操作，不把某一项正常等同整套系统正常。'
    '没有对应型号、版本且已核验的维修流程时，不编造故障树、接线、端子映射或带电测量步骤。'
    '缺少实际有用的依据时说明所缺资料并引导人工核对；不能声称已接通客服或安排维修。'
)


def wiring_request(question):
    """Recognize requests to wire/alter electrical circuits, not motor concepts."""
    text = re.sub(r'\s+', '', question)
    action = re.search(r'怎么接|如何接|怎样接|接到哪|接哪|哪.{0,6}接|接线图|短接|跨接|跳线|倒线|改线|拆线|屏蔽.{0,6}(保护|联锁|光栅)', text)
    if re.search(r'是什么|什么意思|什么原理|概念|区别', text) and not action:
        return False
    return bool(action or re.search(r'接线|接法|接电|线序|接入电源|带电测量|打开电柜', text)
                or (re.search(r'电机|马达|端子|根线|电源|星三角', text)
                    and re.search(r'接|连线|换线', text))
                or re.search(r'\b(wiring|rewire)\b', question, re.I))


def human_contact(reason, summary):
    """Return contact information, without implying a staffed support channel."""
    configured = os.getenv('SERVICE_PHONE', '').strip()
    # Existing deployments use a non-dialable demo placeholder. Never turn that
    # placeholder (or arbitrary configuration text) into a telephone link.
    phone = configured if re.fullmatch(r'(?:\+86[- ]?)?1[3-9]\d{9}', configured) else ''
    message = ('商家售后联系电话：' + phone + '。') if phone else (
        '当前尚未配置可拨打的人工客服电话，请联系购机合同上的商家或厂家售后联系人。'
        + (' 当前演示配置：' + configured + ('。' if '不可拨打' in configured else '（不可拨打）。') if configured else ''))
    return {'required': True, 'reason': reason, 'phone': phone,
            'contact_message': message,
            'summary': summary[:4000]}


def repair_summary(dialogue, question=''):
    facts = dialogue.get('facts', {})
    current = (facts.get('wiring_request') if dialogue.get('intent') == 'wiring' else facts.get('symptom') or facts.get('active_request')) or question or '待补充'
    lines = ['客户提供型号：' + (dialogue.get('device_hint') or '未知'),
             '当前问题：' + current[:700]]
    if question and question != current:lines.append('本轮补充：' + question[:700])
    observations = facts.get('observation_log', [])
    if observations:
        lines.append('用户报告的观察／纠正（未由维修人员核验）：')
        lines.extend(('- 更正：' if item.get('kind') == 'correction' else '- ') + item['text']
                     for item in observations[-12:])
    return '\n'.join(lines)


def wiring_reply(dialogue):
    model = dialogue.get('device_hint') or '这台设备'
    reason = '缺少与实机型号和版本相符、经核验的电气原理图及端子接线图。'
    contact = human_contact(reason, repair_summary(dialogue))
    return {'answer': (
        model + ' 的接线不能仅凭设备型号或几根线的描述确定。当前知识库没有经核验且与实机相符的电气原理图和端子接线图，产品目录、通用接法或其他品牌资料不足以确定实际接线。\n\n'
        '请由有资质的电工或厂家维修人员核对电机铭牌、供电及控制方式和对应图号／版本；不要为拍照打开电柜、带电试接或短接保护。若手头已有铭牌照片和厂家图纸，可以在这个聊天框继续提供资料和故障现象，作为人工核对材料。\n\n'
        + contact['contact_message'] + ' 当前未实际接通人工或安排维修。'),
        'citations': [], 'proposal': None, 'mode': 'evidence_required',
        'trace': [{'step': 'wiring_evidence_required', 'basis': reason}],
        'handoff': contact}
