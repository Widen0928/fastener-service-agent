"""Consultation policies; warranty eligibility is always verified by people."""
import os

def handoff(question):
    if not any(w in question for w in ['保修','质保','报修','人工客服','转人工']):return None
    phone=os.getenv('SERVICE_PHONE','').strip()
    contact=('请拨打人工售后电话：'+phone+'。') if phone else '请联系购机合同上的销售或厂家售后联系人；当前尚未配置经核实的人工客服电话。'
    return ('可以帮你整理人工售后需要的信息。建议准备：\n\n'
            '1. 设备铭牌照片、型号及出厂编号（暂时找不到也可以先咨询）。\n'
            '2. 购机合同、发票或其他购买凭证，以及购买/交付日期。\n'
            '3. 故障现象、报警原文、首次出现时间和已做过的检查；可附现场照片或视频。\n'
            '4. 方便联系的方式及设备所在地。\n\n'
            '以上是通用准备清单，并非徕富官方保修条款。是否在保、费用及维修安排，需由人工根据合同和设备情况确认。\n\n'+contact+
            '\n也可以通过下方“维修反馈”提交问题；提交反馈不代表已安排维修。')

def notify_feedback(identifier,question,note):
    import smtplib,ssl
    from email.message import EmailMessage
    host=os.getenv('FEEDBACK_SMTP_HOST','');sender=os.getenv('FEEDBACK_SMTP_USER','');recipient=os.getenv('FEEDBACK_TO','')
    if not all([host,sender,recipient,os.getenv('FEEDBACK_SMTP_PASSWORD')]):return 'not_configured'
    msg=EmailMessage();msg['Subject']='设备咨询维修反馈 '+identifier;msg['From']=sender;msg['To']=recipient
    msg.set_content('客户问题：\n'+question+'\n\n客户补充（未核验）：\n'+note)
    try:
        port=int(os.getenv('FEEDBACK_SMTP_PORT','465'))
        with smtplib.SMTP_SSL(host,port,timeout=10,context=ssl.create_default_context()) as smtp:
            smtp.login(sender,os.environ['FEEDBACK_SMTP_PASSWORD']);smtp.send_message(msg)
        return 'sent'
    except Exception:return 'failed'
