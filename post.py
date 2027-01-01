"""다뿌셔 릴스 자동 게시 (알까기 택틱스 자동 게시 코드를 바탕으로 만듦)

매일 SLOTS 시각마다 queue.csv 에서 맨 위의 ready 한 줄을 인스타그램 릴스로 올리고 결과를 적습니다.
  python post.py wait    곧 게시 시각이면 기다렸다가 올림 (예약 실행)
  python post.py post    지난 게시 시각의 몫이 남았을 때만 바로 올림
  python post.py check   열쇠와 계정만 확인 (아무것도 올리지 않음)
"""
import csv, os, re, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
import requests

KST = timezone(timedelta(hours=9))
SLOTS = ('14:00', '18:00')   # 하루 2개
LATE_HOURS = 4               # 이보다 늦으면 그 시각의 몫은 건너뜀 (한꺼번에 몰아 올리지 않게)
TRIES = 5
USERNAME = 'dabbusyeo_asmr'  # 다른 계정에는 절대 올리지 않음
ACCOUNT = '17841433171114815'  # 다뿌셔 계정 번호 (공개된 번호이고 열쇠가 아님)
HOST = 'https://graph.facebook.com/v26.0'
UPLOAD = 'https://rupload.facebook.com/ig-api-upload/v26.0'
QUEUE = 'queue.csv'
FIELDS = ['id', 'video', 'cover_ms', 'text', 'status', 'slot', 'tries', 'result', 'ai']   # ai: 1이면 AI 음성이 든 영상이라고 표시함 (인스타그램 규칙)


def now():
    return datetime.now(KST)


def log(*a):
    print(now().strftime('[%m-%d %H:%M:%S]'), *a, flush=True)


def key():
    return os.environ.get('IG_TOKEN', '').strip()


def redact(x):
    x, k = str(x), key()
    if k:
        x = x.replace(k, '***').replace(quote(k, safe=''), '***')
    return re.sub(r'(access_token=|input_token=)[^&\s\'")]+', r'\1***', x)


def call(method, url, **kw):
    try:
        r = requests.request(method, url, **{'timeout': 60, **kw})
    except requests.RequestException as e:
        raise RuntimeError('서버 연결 실패: ' + redact(e)[:200]) from None
    try:
        b = r.json()
    except ValueError:
        b = {'error': r.text[:200]}
    if r.status_code >= 400 or 'error' in b:
        e = b.get('error', b)
        raise RuntimeError(redact(f"{r.status_code} {e.get('message', e) if isinstance(e, dict) else e}"))
    return b


def get(path, **p):
    return call('GET', f'{HOST}/{path}', params={**p, 'access_token': key()})


def post(path, **p):
    return call('POST', f'{HOST}/{path}', data={**p, 'access_token': key()})


def account():
    """열쇠가 다뿌셔 계정에 닿는지 확인하고 그 번호를 돌려줍니다."""
    i = os.environ.get('IG_USER_ID', '').strip() or ACCOUNT
    seen = get(i, fields='id,username').get('username')
    if seen == USERNAME:
        return i
    raise RuntimeError(f'이 열쇠로는 @{USERNAME} 계정에 닿지 못합니다. 닿은 계정: {seen}')


def first(text):
    return text.strip().split('\n')[0].strip()


def already(uid, text):
    """같은 설명 글로 이미 올라간 릴스가 있으면 그 번호 (기록에 실패했어도 두 번 올리지 않게)"""
    for m in get(f'{uid}/media', fields='id,caption', limit=30).get('data', []):
        if first(m.get('caption') or '') == first(text):
            return m['id']


def reachable(url):
    try:
        return requests.head(url, timeout=30, allow_redirects=True).status_code == 200
    except requests.RequestException:
        return False


def container(uid, r, url=''):
    """영상을 인스타그램에 넘기고 처리가 끝나면 그 번호를 돌려줌 (아직 게시하지 않음)"""
    p = {'media_type': 'REELS', **({'video_url': url} if url else {'upload_type': 'resumable'}), 'caption': r['text'], 'share_to_feed': 'true'}
    if r['cover_ms']:
        p['thumb_offset'] = r['cover_ms']
    if r['ai']:
        p['is_ai_generated'] = 'true'
    cid = post(f'{uid}/media', **p)['id']
    if not url:
        size = os.path.getsize(r['video'])
        with open(r['video'], 'rb') as f:
            call('POST', f'{UPLOAD}/{cid}', data=f, timeout=300,
                 headers={'Authorization': f'OAuth {key()}', 'offset': '0', 'file_size': str(size)})
    for _ in range(40):
        s = get(cid, fields='status_code,status')
        if s.get('status_code') == 'FINISHED':
            return cid
        if s.get('status_code') in ('ERROR', 'EXPIRED'):
            raise RuntimeError('영상 처리 실패: ' + str(s.get('status')))
        time.sleep(15)
    raise RuntimeError('영상 처리가 10분 안에 끝나지 않았습니다')


def ways(r):
    """영상을 넘기는 방법: 공개 주소를 알려 주기, 파일을 직접 보내기 (인스타그램이 한쪽을 가끔 거절해서 번갈아 씀)"""
    base = os.environ.get('VIDEO_BASE', '').rstrip('/')
    url = base and f"{base}/{r['video']}"
    return ([('주소', url)] if url and reachable(url) else []) + [('파일', '')]


def reel(uid, r):
    err = None
    for name, url in ways(r) * 2:
        try:
            cid = container(uid, r, url)
        except RuntimeError as e:
            err = e
            log(f'{name} 방법 실패:', redact(e)[:300])
            time.sleep(10)
            continue
        log('영상 처리 끝:', name)
        return post(f'{uid}/media_publish', creation_id=cid)['id']   # 게시는 한 번만 (두 번 올라가지 않게)
    raise err


def load():
    with open(QUEUE, encoding='utf-8-sig', newline='') as f:
        return [{k: (r.get(k) or '').strip() for k in FIELDS} for r in csv.DictReader(f)]


def save(rows):
    with open(QUEUE, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


def git(*a):
    return subprocess.run(['git', *a]).returncode == 0


def commit(msg):
    if not os.environ.get('GITHUB_ACTIONS'):
        return
    git('add', QUEUE)
    if git('diff', '--cached', '--quiet'):
        return
    git('commit', '-qm', msg)
    for _ in range(3):
        if git('push', '-q', 'origin', 'HEAD:main'):
            return
        git('pull', '-q', '--rebase', 'origin', 'main')
    raise RuntimeError('게시 결과를 저장소에 기록하지 못했습니다')


def sync():
    if not os.environ.get('GITHUB_ACTIONS'):
        return True
    return git('fetch', '-q', 'origin', 'main') and git('reset', '-q', '--hard', 'origin/main')


def slots(t):
    """t 앞뒤 하루의 게시 시각"""
    for d in (-1, 0, 1):
        for s in SLOTS:
            h, m = map(int, s.split(':'))
            yield (t + timedelta(days=d)).replace(hour=h, minute=m, second=0, microsecond=0)


def due(rows, t):
    """지금 올려야 할 게시 시각 (없으면 None)"""
    last = max(s for s in slots(t) if s <= t)
    k = f'{last:%Y-%m-%d %H:%M}'
    if t - last > timedelta(hours=LATE_HOURS) or any(r['slot'] == k and r['status'] in ('posted', 'failed') for r in rows):
        return None
    return k


def run_post():
    rows = load()
    k = due(rows, now())
    r = next((r for r in rows if r['status'] == 'ready'), None)
    if not k or not r:
        log('지금 올릴 것이 없습니다.' if r else '올릴 영상이 남지 않았습니다.')
        return 0
    log('게시 시작', r['id'], '시각', k)
    bad = 0
    try:
        if not os.path.exists(r['video']):
            raise RuntimeError('영상 파일이 없습니다: ' + r['video'])
        uid = account()
        pid = already(uid, r['text']) or reel(uid, r)
        r.update(status='posted', slot=k, result=f'{now():%Y-%m-%d %H:%M} 게시 완료 (id {pid})')
    except Exception as e:
        bad = 1
        r['tries'] = str(int(r['tries'] or 0) + 1)
        r['result'] = f'{now():%Y-%m-%d %H:%M} 실패: {redact(e)}'[:300]
        if int(r['tries']) >= TRIES:
            r.update(status='failed', slot=k)
    log(r['result'])
    save(rows)
    commit(f"게시 결과: {r['id']} {r['status']}")
    log('남은 영상', sum(x['status'] == 'ready' for x in rows))
    return bad


def chain(nxt):
    """다음 시각이 가까우면 이어 기다릴 실행을 하나 불러 둠 (GitHub 예약은 몇 시간씩 빠질 때가 있음)"""
    lim = int(os.environ.get('WAIT_MINUTES') or 0)
    if not os.environ.get('GITHUB_ACTIONS') or not lim or nxt - now() > timedelta(minutes=lim - 5):
        return
    r = subprocess.run(['gh', 'workflow', 'run', 'post.yml', '-f', 'mode=wait'], capture_output=True, text=True)
    log('다음 실행을 불러 둠' if r.returncode == 0 else '다음 실행을 부르지 못함: ' + redact(r.stderr)[:200])


def run_wait():
    end = now() + timedelta(minutes=int(os.environ.get('WAIT_MINUTES') or 0))
    code = 0
    while True:
        if not sync():
            raise SystemExit('최신 게시 목록을 받지 못해, 두 번 올리지 않도록 멈춥니다.')
        if due(load(), now()):
            bad = run_post()
            code = bad   # 다시 해서 올라갔으면 실패로 치지 않음
            if bad and due(load(), now()) and now() + timedelta(minutes=2) < end:
                log('1분 뒤에 다시 해 봅니다.')
                time.sleep(60)
                continue
        nxt = min(s for s in slots(now()) if s > now())
        left = any(r['status'] == 'ready' for r in load())
        if nxt > end or not left:
            log('이번 실행을 마칩니다. 다음 시각', f'{nxt:%m-%d %H:%M}')
            if left:
                chain(nxt)
            return code
        log('기다립니다:', f'{nxt:%m-%d %H:%M}')
        time.sleep((nxt - now()).total_seconds() + 2)


def run_check():
    uid = account()
    log(f'계정 연결 성공: @{USERNAME}', uid)
    log('최근 게시물 읽기 성공', len(get(f'{uid}/media', fields='id,caption', limit=30).get('data', [])))
    try:
        log('게시 한도', get(f'{uid}/content_publishing_limit', fields='quota_usage,config').get('data'))
    except Exception as e:
        log('게시 한도는 읽지 못함:', redact(e))
    rows = load()
    miss = [r['video'] for r in rows if r['status'] == 'ready' and not os.path.exists(r['video'])]
    log('올릴 영상', sum(r['status'] == 'ready' for r in rows), '없는 파일', miss)
    r = next((r for r in rows if r['status'] == 'ready'), None)
    if r and not miss:
        for name, url in ways(r):   # 올리기 직전까지만 해 보고 게시하지 않음 (하루 뒤 저절로 사라짐)
            try:
                container(uid, r, url)
                log(f'{name} 방법으로 게시 직전까지 성공:', r['id'])
            except RuntimeError as e:
                log(f'{name} 방법 실패:', redact(e)[:300])
    return 1 if miss else 0


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'check'
    if not key():
        log('아직 IG_TOKEN 이 없어 아무것도 하지 않습니다.')
        sys.exit(1 if mode == 'check' else 0)
    sys.exit({'post': run_post, 'wait': run_wait, 'check': run_check}[mode]())
