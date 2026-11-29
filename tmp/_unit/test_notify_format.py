# -*- coding: utf-8 -*-
"""通知格式改造的单元测试：裁剪 / 语言跟随 / 11 种渠道 / 结果判定。

不起网络：把 notify 的 HTTP 出口全部替换成本地记录器，检查真实构造的请求。
"""
import io
import os
import sys

REPO = r'D:\Workspace\DSH\fn-emule'
sys.path.insert(0, os.path.join(REPO, 'src', 'emule', 'app', 'server'))
import notify

FAILS = []


def check(name, cond, detail=''):
    if cond:
        print('  ok   ' + name)
    else:
        print('  FAIL ' + name + ' ' + str(detail)[:200])
        FAILS.append(name)


print('1) 渠道表：11 种，含企业微信应用消息与飞书')
keys = list(notify.CHANNEL_TYPES.keys())
check('共 11 种', len(keys) == 11, keys)
for need in ('wecom_app', 'feishu'):
    check('含 %s' % need, need in keys)
check('企业微信应用消息的密钥字段是 corpsecret',
      notify.CHANNEL_TYPES['wecom_app']['secrets'] == ('corpsecret',))
check('飞书的密钥字段含 secret',
      'secret' in notify.CHANNEL_TYPES['feishu']['secrets'])

print('2) _clip 按 UTF-8 字节裁，超长显式标注')
short = '你好'
check('未超长原样返回', notify._clip(short, 100) == short)
# 一个汉字 3 字节，600 字节只装得下 200 个汉字
long_cn = '汉' * 400
clipped = notify._clip(long_cn, 600)
check('超长被裁剪', len(clipped) < len(long_cn))
check('不超过预算（含后缀）', len(clipped.encode('utf-8')) <= 600,
      len(clipped.encode('utf-8')))
check('带截断说明', '已截断' in clipped)
check('裁在字符边界（无乱码）', clipped.replace('…(过长已截断)', '').encode('utf-8').decode('utf-8') ==
      clipped.replace('…(过长已截断)', ''))
check('预算 1800 / 240', notify.MAX_TEXT_BYTES == 1800 and notify.MAX_TITLE_BYTES == 240)

print('3) _compose 把标题与正文拼成一条，也要过裁剪')
one = notify._compose('T', 'B')
check('标题+正文', one == 'T\nB', repr(one))
check('只有正文', notify._compose('', 'B') == 'B')
check('只有标题', notify._compose('T', '') == 'T')
check('两者都空', notify._compose('', '') == '')
big = notify._compose('T', '汉' * 1000)
check('合成后仍受预算约束', len(big.encode('utf-8')) <= notify.MAX_TEXT_BYTES,
      len(big.encode('utf-8')))

print('4) 语言跟随：normalize_lang')
for raw, want in ((('en'), 'en'), ('EN', 'en'), ('en-US', 'en'), ('zh', 'zh'),
                  ('zh-CN', 'zh'), ('', 'zh'), (None, 'zh'), ('fr', 'zh')):
    check('normalize_lang(%r) == %s' % (raw, want), notify.normalize_lang(raw) == want)

print('5) render：按语言只发一种，不拼双语')
t_zh, b_zh = notify.render('中文标题', 'EN title', ['第一行', '时间：X'],
                           ['Line one', 'Time: X'], 'zh')
check('中文标题', t_zh == '中文标题', t_zh)
check('中文正文', b_zh == '第一行\n时间：X', repr(b_zh))
check('中文版里没有英文', 'Line one' not in b_zh and 'EN title' not in t_zh)
t_en, b_en = notify.render('中文标题', 'EN title', ['第一行', '时间：X'],
                           ['Line one', 'Time: X'], 'en')
check('英文标题', t_en == 'EN title', t_en)
check('英文正文', b_en == 'Line one\nTime: X', repr(b_en))
check('英文版里没有中文', '第一行' not in b_en and '中文标题' not in t_en)
check('两版都不出现斜杠拼接', '/' not in t_zh and '/' not in t_en)

print('6) render 保留正文里的空行（段落分隔）')
_, body = notify.render('t', 't', ['A', '', 'B'], ['A', '', 'B'], 'zh')
check('空行保留', body == 'A\n\nB', repr(body))

print('7) _result 的三种判定')
r = notify._result(200, '{"code":200}', expect_json_code=200)
check('Bark 200 成功', r['ok'] is True, r)
r = notify._result(200, '{"code":400,"message":"bad key"}', expect_json_code=200)
check('Bark 业务码不对算失败', r['ok'] is False and 'bad key' in r['detail'], r)
r = notify._result(200, '{"ok":true}', expect_bool_field='ok')
check('Telegram ok=true 成功', r['ok'] is True, r)
r = notify._result(200, '{"ok":false,"description":"chat not found"}', expect_bool_field='ok')
check('Telegram ok=false 算失败', r['ok'] is False and 'chat not found' in r['detail'], r)
r = notify._result(200, '{"errcode":0}')
check('errcode 未指定时只看 HTTP', r['ok'] is True, r)
r = notify._result(500, 'boom')
check('HTTP 500 算失败', r['ok'] is False, r)

print('8) _result_errcode 支持飞书的 code 字段')
r = notify._result_errcode(200, '{"errcode":0}')
check('企业微信 errcode=0 成功', r['ok'] is True, r)
r = notify._result_errcode(200, '{"errcode":93000,"errmsg":"invalid webhook"}')
check('企业微信 errcode 非 0 失败', r['ok'] is False and 'invalid webhook' in r['detail'], r)
r = notify._result_errcode(200, '{"code":0}', code_field='code')
check('飞书 code=0 成功', r['ok'] is True, r)
r = notify._result_errcode(200, '{"code":19021,"msg":"sign match fail"}', code_field='code')
check('飞书 code 非 0 失败', r['ok'] is False and 'sign match fail' in r['detail'], r)

print('9) 真实构造的请求里，正文都过了裁剪')
sent = []


def fake_post_json(url, payload, headers=None, timeout=None):
    sent.append(payload)
    # 各家的成功码不同：WxPusher 是 1000，飞书是 code=0，Bark 是 200，Telegram 看 ok
    if 'wxpusher' in url:
        return 200, '{"code":1000}'
    if 'open.feishu.cn' in url or 'feishu' in url:
        return 200, '{"code":0}'
    if 'telegram' in url:
        return 200, '{"ok":true}'
    if 'qyapi' in url or 'dingtalk' in url:
        return 200, '{"errcode":0}'
    return 200, '{"code":200}'


def fake_post_form(url, fields, timeout=None):
    sent.append(fields)
    return 200, '{"code":0}'


notify._post_json = fake_post_json
notify._post_form = fake_post_form

huge = '汉' * 2000
cases = [
    ('bark', {'server': 'https://x', 'key': 'k'}),
    ('serverchan', {'sendkey': 'SCT1'}),
    ('pushplus', {'token': 't'}),
    ('wxpusher', {'app_token': 'a', 'uids': '1'}),
    ('telegram', {'bot_token': 'b', 'chat_id': '1'}),
    ('wecom', {'key': 'k'}),
    ('dingtalk', {'url': 'https://x/y'}),
    ('feishu', {'url': 'https://x/y'}),
    ('slack', {'url': 'https://x/y'}),
    ('webhook', {'url': 'https://x/y'}),
]
for ctype, cfg in cases:
    sent.clear()
    # 飞书的成功码是 code=0，其它渠道用 200/1000/errcode；按渠道类型给对应响应
    if ctype == 'feishu':
        notify._post_json = lambda url, payload, headers=None, timeout=None: (
            sent.append(payload), (200, '{"code":0}'))[1]
    else:
        notify._post_json = fake_post_json
    res = notify.send({'type': ctype, 'config': cfg}, 'T', huge)
    check('%s 发送成功' % ctype, res.get('ok') is True, res)
    blob = str(sent[0]) if sent else ''
    # 粗检：请求体里不该出现 2000 个汉字（会被裁到 1800 字节≈600 字）
    check('%s 正文被裁剪' % ctype, blob.count('汉') < 1000, blob.count('汉'))

io.open(os.path.join(REPO, 'tmp', '_unit', '_notify_probe.txt'), 'w',
        encoding='utf-8').write('\n'.join(FAILS))
print('')
if FAILS:
    print('FAILED: ' + ', '.join(FAILS))
    sys.exit(1)
print('ALL PASS')
