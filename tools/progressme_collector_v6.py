"""EnglishLab Autonomous Collector v6. Local, read-only browser observations.
Put this file in englishlab/tools. Default: passive. --scan-homework: opt-in
navigation using confirmed visible homework titles, never lesson-open or submit.
No external API calls, cookie extraction or browser protection changes.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT / '.private'
OUT = PRIVATE / 'progressme-collector'
PROFILE = PRIVATE / 'progressme-browser'

JS = r'''() => {
 const visible = e => !!e && e.getClientRects().length > 0 && !e.closest('[aria-hidden="true"]') && getComputedStyle(e).visibility !== 'hidden';
 const list = (root, sel) => Array.from(root.querySelectorAll(sel)).filter(visible);
 const text = e => (e?.innerText || '').trim();
 const clean = s => (s || '').trim().replace(/\s+/g,' ');
 const unique = a => [...new Set(a.filter(Boolean))];
 const iconEvidence = root => {
   const attrs = e => ({tag:e.tagName.toLowerCase(), classes:Array.from(e.classList).slice(0,12),
       title:clean(e.getAttribute('title')).slice(0,200), aria_label:clean(e.getAttribute('aria-label')).slice(0,200),
       data_state:clean(e.getAttribute('data-state')).slice(0,80),
       svg_title:clean(e.querySelector('title')?.textContent).slice(0,200)});
   return list(root,'svg,[title],[aria-label],[data-state],[class*="badge"],[class*="status"],[class*="icon"],[class*="pin"]').slice(0,60).map(attrs);
 };
 const modals = list(document,'.classroom-materials-modal');
 const materialPanels = list(document,'.classroom-student-materials');
 const catalogPanel = materialPanels.find(e=>list(e,'.book-card-avatar-card').length) || modals.find(e=>list(e,'.book-card-avatar-card').length);
 // The catalog and book detail can be rendered in different modal containers.
 let catalog = null, book = null;
 const allCards = list(document,'.book-card-avatar-card');
 const declared = (document.body?.innerText || '').match(/Кол-во материалов:\s*(\d+)/);
 const cards = catalogPanel ? list(catalogPanel,'.book-card-avatar-card') : allCards;
 if (cards.length && (catalogPanel || declared || materialPanels.length || modals.length)) {
   const names = cards.map(e=>clean(text(e.querySelector('.avatar-card-name_wrap')) || text(e.querySelector('p.fw-medium')))).filter(Boolean);
   const m = (catalogPanel ? text(catalogPanel) : text(document.body)).match(/Кол-во материалов:\s*(\d+)/) || declared;
   if (names.length) catalog = {books:unique(names), card_count:cards.length, declared_count:m?Number(m[1]):null};
 }
 const details = list(document,'.book-details');
 const detail = details.length===1 ? details[0] : null;
 const detailPanel = detail?.closest('.classroom-materials-modal,.classroom-student-materials,.modal-content') || null;
 if (detail) {
   const name = clean(text(detail.querySelector('h1')));
   const rows = list(detailPanel || document,'.book-lesson');
   const lessons = rows.map(e=>{
     const header=e.querySelector('.unit_li__header') || e;
     const raw=text(header).split('\n').map(clean).filter(Boolean).filter(s=>s!=='Открыть урок');
     const title=raw.find(s=>/^Lesson\s+\d+[.\s:]/i.test(s)) || raw.find(s=>s.length>2) || null;
     return {title, row_text:raw.join('\n'), open_button:!!e.querySelector('button.open_lesson-desc'), status_evidence:iconEvidence(header), completion:'unknown'};
   }).filter(x=>x.title);
   if (name && lessons.length) book={name, lessons, visible_row_count:rows.length};
 }
 const modalOpen = !!(modals.length || materialPanels.length || (declared && allCards.length));
 const sections = list(document,'.sections-list_item').map(e=>clean(text(e)));
 const current = list(document,'.sections-list_item.current').map(e=>clean(text(e)));
 const readFields = root => list(root,'[data-testid="exercise-answer-input-wrapper"]').map(w=>{
      const i=list(w,'input:not([type="password"]):not([type="hidden"]),textarea,[contenteditable="true"]')[0] || list(w,'[data-testid="exercise-answer-input"]')[0];
      return {answer:i && !i.matches('input[type="password"],input[type="hidden"]') ? String(i.value ?? i.innerText ?? '').slice(0,2000):null, context:text(w.parentElement).slice(0,1500)};
 });
 const sectionData = list(document,'.section-wrap').map(e=>{
   const name=clean(text(e.querySelector('.lesson-section-header')));
   const fields=readFields(e);
   const raw=text(e);
   return {name,text:raw.slice(0,200000),truncated:raw.length>200000,field_count:fields.length,fields};
 }).filter(x=>x.name && x.text);
 const body = document.body?.innerText || '';
 return {catalog,book,sections:unique(sections),current:unique(current),section_data:sectionData,
   modal_open:modalOpen, homework_fields:readFields(document), body:body.slice(0,200000), body_truncated:body.length>200000,
   diagnostics:{material_panels:materialPanels.length,material_modals:modals.length,visible_cards:allCards.length,selected_cards:cards.length,declared_count:declared?Number(declared[1]):null,book_details:details.length,section_containers:sectionData.length,body_chars:body.length}};
}'''


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def route(url):
    try:
        p = urlsplit(url)
    except ValueError:
        return None
    if p.scheme != 'https' or p.hostname != 'progressme.ru':
        return None
    parts = p.path.strip('/').split('/')
    if len(parts) < 2 or parts[0] != 'classroom' or not parts[1]:
        return None
    result = {'classroom_key': digest([p.hostname, parts[1]])}
    if len(parts) == 6 and parts[2] == 'lesson' and parts[4] == 'section':
        result.update(kind='section', lesson_key=digest([p.hostname,parts[1],parts[3]]), section_key=digest([p.hostname,parts[1],parts[3],parts[5]]))
    elif len(parts) == 4 and parts[2] == 'homework':
        result.update(kind='homework', homework_key=digest([p.hostname,parts[1],parts[3]]))
    else:
        result.update(kind='classroom')
    return result


def records(r, d):
    base = {'classroom_key':r['classroom_key']}
    if d.get('catalog'):
        yield 'catalog',r['classroom_key'],{**base,**d['catalog'],'coverage':'visible_catalog'}
    if d.get('book'):
        b=d['book']; key=digest([r['classroom_key'],b['name']])
        yield 'book',key,{**base,**b,'book_key':key,'identity':'provisional_name','coverage':'visible_rows','completion':'unknown'}
    if d.get('modal_open'):
        return
    if r['kind']=='section':
        current=d.get('current',[])
        if len(current)!=1: return
        name=current[0]
        if re.search(r'for teachers|для преподавател',name,re.I): return
        matches=[x for x in d.get('section_data',[]) if x['name']==name]
        # Do not attach another section's text during route transitions.
        if len(matches)!=1: return
        s=matches[0]
        yield 'section',r['section_key'],{**base,'lesson_key':r['lesson_key'],'section_key':r['section_key'],**s,'section_names':d.get('sections',[]),'completion':'unknown','coverage':'visible_section'}
    elif r['kind']=='homework' and d.get('body','').strip():
        # This is an unclassified local capture, not an assessment result.
        yield 'homework',r['homework_key'],{**base,'homework_key':r['homework_key'],'text':d['body'],'truncated':d['body_truncated'],'fields':d.get('homework_fields',[]),'completion':'unknown','coverage':'visible_page'}


def save(kind,key,data,out=OUT):
    folder=out/kind; folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    h=digest(data); path=folder/f'{key}.json'
    if path.exists():
        try:
            if json.loads(path.read_text(encoding='utf-8')).get('content_hash')==h: return False
        except (ValueError,OSError): pass
    obj={'schema_version':1,'kind':kind,'content_hash':h,'captured_at':datetime.now(timezone.utc).isoformat(),**data}
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); os.chmod(tmp,0o600); tmp.replace(path)
    return True



# Read the exact confirmed sidebar structure, not the colours or ancestor trees.
HOMEWORK_JS = r'''() => {
 const clean = s => (s || '').replace(/\s+/g,' ').trim();
 const visible = e => !!e && e.getClientRects().length > 0 && !e.closest('[aria-hidden="true"]') && getComputedStyle(e).visibility !== 'hidden';
 const cards = [...document.querySelectorAll('.homework-lesson-item')].filter(visible);
 const rows = cards.map(e => {
   const text = clean(e.innerText);
   const label = text.match(/^По (?:текущему )?уроку\s+/i);
   const icons = [...e.querySelectorAll('.homework-lesson-status i, .homework-lesson-status svg')].filter(visible).flatMap(i=>[...i.classList].filter(c=>c.startsWith('iconedv-')));
   return {title:label ? text.slice(label[0].length).trim() : '', label:label ? label[0].trim() : '', text, icons:[...new Set(icons)].sort()};
 });
 const headings = [...document.querySelectorAll('h1,h2,h3')].filter(visible).filter(e=>!e.closest('.homework-lesson-item')).map(e=>clean(e.innerText)).filter(Boolean);
 return {url:location.href, rows, card_count:cards.length, headings, submitted_banner:/Вы отправили это домашнее задание на проверку учителю/i.test(document.body.innerText||'')};
}'''


def status(row):
    icons=set(row['icons'])
    if 'iconedv-Hourglass' in icons and 'iconedv-Done' not in icons: return 'submitted'
    if 'iconedv-Done' in icons and 'iconedv-Hourglass' not in icons: return 'done_indicator'
    return 'unknown'


def validated_rows(data):
    rows=data['rows']
    if not rows or len(rows)!=data['card_count'] or len(rows)>500: return None
    if any(not x['title'] or len(x['title'])>500 for x in rows): return None
    return rows


def report_for(r, data):
    rows=validated_rows(data)
    if not rows or r['kind']!='homework': return None
    # Same contract consumed by progressme_activity.parse_report.
    return {'classroom_key':r['classroom_key'], 'homework_key':r['homework_key'],
            'current_homework':{'submitted_banner':data['submitted_banner'],'headings':data['headings'][:12]},
            'row_label_count':len(rows),'coverage':'rendered_dom_only',
            'rows':[{'label':x['label'],'path':[{'tag':'div','classes':['homework-lesson-item'],'text':x['text'],
                        'icons':[{'tag':'i','classes':[c]} for c in x['icons']]}]} for x in rows]}


def atomic_json(path, obj):
    import tempfile
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd, name=tempfile.mkstemp(prefix='.collector-',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f: json.dump(obj,f,ensure_ascii=False,indent=2); f.write('\n')
        os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)


def activity_signature(report):
    # Compare normalized rows, not verbose diagnostics from the old v3/v4 probe.
    result=[]
    for row in report.get('rows',[]):
        nodes=[n for n in row.get('path',[]) if 'homework-lesson-item' in n.get('classes',[])]
        if len(nodes)!=1: continue
        n=nodes[0]
        title=re.sub(r'^По (?:текущему )?уроку\s+', '', ' '.join(n.get('text','').split()), flags=re.I)
        icons=sorted({c for i in n.get('icons',[]) for c in i.get('classes',[]) if c.startswith('iconedv-')})
        result.append((title,icons))
    return [report.get('classroom_key'),report.get('row_label_count'),sorted(result)]


def publish_activity(r, data, out=OUT):
    report=report_for(r,data)
    if report is None: return 'unrecognized'
    path=out/'activity'/f"{r['classroom_key']}.json"
    try: prior=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError): prior={}
    if activity_signature(prior)==activity_signature(report): return 'unchanged'
    # A shorter rendered list may be a loading/virtualization state, not removal.
    if isinstance(prior.get('row_label_count'),int) and prior['row_label_count']>report['row_label_count']:
        return 'shorter_list_not_published'
    atomic_json(path,report)
    return 'published'


def compact(rows):
    from collections import Counter
    counts=Counter(status(x) for x in rows)
    return f"ДЗ: {len(rows)} | на проверке: {counts['submitted']} | галочка: {counts['done_indicator']} | неизвестно: {counts['unknown']}"


def local_summary(out=OUT):
    result={k:len(list((out/k).glob('*.json'))) for k in ('catalog','book','section','homework','activity')}
    identified=0
    for p in (out/'homework').glob('*.json'):
        try: identified+=bool(json.loads(p.read_text(encoding='utf-8')).get('title'))
        except (OSError,ValueError): pass
    result['homework_with_title']=identified
    return result


def active_title(data):
    rows=validated_rows(data) or []
    headings=set(data['headings'])
    matches=[x for x in rows if x['title'] in headings]
    return matches[0] if len(matches)==1 else None


async def live_url(page):
    return await asyncio.wait_for(page.main_frame.evaluate('() => location.href'),5)


async def sample(page):
    url=await live_url(page); r=route(url)
    if not r: return None
    d=await asyncio.wait_for(page.main_frame.evaluate(JS),10)
    hw=await asyncio.wait_for(page.main_frame.evaluate(HOMEWORK_JS),10) if r['kind']=='homework' else None
    if await live_url(page)!=url or (hw and hw['url']!=url): return None
    return url,r,d,hw


async def stable(page, expected=None, classroom=None, timeout=16):
    end=asyncio.get_running_loop().time()+timeout
    while asyncio.get_running_loop().time()<end and not page.is_closed():
        try:
            a=await sample(page); await asyncio.sleep(.8); b=await sample(page)
        except Exception:
            await asyncio.sleep(.4); continue
        if not a or not b or a[0]!=b[0]: continue
        if classroom and b[1]['classroom_key']!=classroom: return None
        if expected is not None:
            if not b[3] or not a[3] or a[3]!=b[3]: continue
            item=active_title(b[3])
            if not item or item['title']!=expected or status(item) not in ('submitted','done_indicator'): continue
            if b[2].get('modal_open') or not b[2].get('body','').strip() or b[2].get('body_truncated'): continue
            if not any(k=='homework' for k,_,_ in records(b[1],b[2])): continue
            if a[2]!=b[2]: continue
        return a,b
    return None


def capture_pair(pair, out=OUT):
    a,b=pair; _,r,d,hw=b
    previous={(k,key):x for k,key,x in records(a[1],a[2])}
    changed=[]
    for kind,key,value in records(r,d):
        if previous.get((kind,key))!=value: continue
        if kind=='homework':
            if not hw or a[3]!=hw: continue
            item=active_title(hw)
            if not item or status(item) not in ('submitted','done_indicator') or value.get('truncated'): continue
            value={**value,'title':item['title'],'homework_status':status(item),'identity':'route_and_unique_heading'}
        if save(kind,key,value,out): changed.append(kind)
    activity=None
    if hw and a[3]==hw and not d.get('modal_open') and not a[2].get('modal_open'):
        activity=publish_activity(r,hw,out)
    return changed,activity


async def select_homework(ctx):
    while True:
        matches=[]
        for p in ctx.pages:
            try:
                url=await live_url(p); r=route(url)
                if r and r['kind']=='homework': matches.append(p)
            except Exception: pass
        if len(matches)==1: return matches[0]
        print(f'Вкладок с ДЗ: {len(matches)}. Оставьте одну вкладку с домашней работой в этом браузере.')
        if (await asyncio.to_thread(input,'Enter — повторить; q — выйти: ')).strip().lower()=='q': return None


async def scan_homework(ctx, limit):
    print('Откройте любое отправленное/проверенное ДЗ. Сборщик будет нажимать только названия таких ДЗ справа, не кнопки уроков или отправки.')
    if (await asyncio.to_thread(input,'Enter — начать обход; q — выйти: ')).strip().lower()=='q': return
    page=await select_homework(ctx)
    if not page: return
    pair=await stable(page)
    if not pair or not pair[1][3] or pair[0][3]!=pair[1][3] or pair[1][2].get('modal_open'):
        print('Список не подтверждён. Обход остановлен.'); return
    initial=pair[1][3]; rows=validated_rows(initial)
    if not rows: print('Карточки не распознаны полностью.'); return
    from collections import Counter
    counts=Counter(x['title'] for x in rows)
    classroom=pair[1][1]['classroom_key']
    eligible=[x['title'] for x in rows if counts[x['title']]==1 and status(x) in ('submitted','done_indicator')]
    capture_pair(pair)
    print(compact(rows),f'| однозначных для обхода: {len(eligible)}')
    captured=0; reason='completed'; visited=set()
    for title in eligible[:limit]:
        try:
            pair=await stable(page,classroom=classroom)
            if not pair or not pair[1][3] or pair[0][3]!=pair[1][3] or pair[1][2].get('modal_open'):
                reason='sidebar_changed'; break
            before=pair[1]; current=active_title(before[3])
            if not current: reason='current_title_not_confirmed'; break
            current_rows=validated_rows(before[3]) or []
            match=[x for x in current_rows if x['title']==title and status(x) in ('submitted','done_indicator')]
            if len(match)!=1: reason='target_not_unique'; break
            if current['title']!=title:
                # Restrict the action to the exact visible title within its card.
                target=page.locator('.homework-lesson-item:visible').get_by_text(title,exact=True)
                if await target.count()!=1 or not await target.is_visible(): reason='title_selector_not_unique'; break
                if await live_url(page)!=before[0]: reason='route_changed'; break
                await target.click(timeout=5000)
            pair=await stable(page,expected=title,classroom=classroom)
            if not pair: reason='navigation_or_content_not_confirmed'; break
            key=pair[1][1]['homework_key']
            if (current['title']!=title and key==before[1]['homework_key']) or key in visited:
                reason='homework_identity_not_unique'; break
            changes,activity=capture_pair(pair)
            visited.add(key); captured+=1
            print(f'{captured}/{min(len(eligible),limit)}: {title} — '+('сохранено' if 'homework' in changes else 'без изменений'),flush=True)
            await asyncio.sleep(1)
        except Exception as e:
            reason=type(e).__name__; break
    print(json.dumps({'eligible':len(eligible),'confirmed_captures':captured,'limit':limit,'stop_reason':reason if captured<len(eligible) else 'completed','local':local_summary()},ensure_ascii=False),flush=True)


async def run_v6(scan,limit,interval):
    from playwright.async_api import async_playwright
    os.umask(0o077)
    if not PROFILE.is_dir(): raise SystemExit('Не найден существующий профиль ProgressMe. Проверьте папку проекта.')
    async with async_playwright() as p:
        ctx=await p.chromium.launch_persistent_context(str(PROFILE),headless=False)
        try:
            if not ctx.pages: await ctx.new_page()
            if ctx.pages[0].url=='about:blank': await ctx.pages[0].goto('https://progressme.ru/',wait_until='domcontentloaded',timeout=30000)
            if scan: await scan_homework(ctx,limit); return
            print('Пассивный режим: откройте ProgressMe в этом браузере. Ctrl+C — остановка.')
            last_warning=None
            while ctx.pages:
                for page in list(ctx.pages):
                    try:
                        if not route(await live_url(page)): continue
                        pair=await stable(page,timeout=3)
                        if not pair: continue
                        changed,activity=capture_pair(pair)
                        if changed: print('Сохранено:',', '.join(changed),flush=True)
                        if activity=='published': print(compact(pair[1][3]['rows']),flush=True)
                        if activity=='shorter_list_not_published' and activity!=last_warning: print('Список стал короче; прежняя активность сохранена.',flush=True)
                        last_warning=activity
                    except Exception as e: print('Снимок пропущен:',type(e).__name__,flush=True)
                await asyncio.sleep(interval)
        finally:
            await ctx.close()
            print('Локальные данные:',json.dumps(local_summary(),ensure_ascii=False))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--summary',action='store_true'); ap.add_argument('--scan-homework',action='store_true'); ap.add_argument('--limit',type=int,default=30); ap.add_argument('--interval',type=float,default=3)
    args=ap.parse_args()
    if not 1<=args.limit<=100 or args.interval<1: ap.error('limit 1–100, interval >= 1')
    if args.summary: print(json.dumps(local_summary(),ensure_ascii=False,indent=2)); return
    try: asyncio.run(run_v6(args.scan_homework,args.limit,args.interval))
    except KeyboardInterrupt: pass

if __name__=='__main__': main()
