"""Read-only inspection of the student's visible homework list.
Place under englishlab/tools. No clicks, submissions, API replay or cloud requests.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / '.private' / 'progressme-browser'
REPORT = ROOT / '.private' / 'progressme-homework-status.json'

JS = r'''() => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const visible = e => !!e && e.getClientRects().length > 0 && !e.closest('[aria-hidden="true"]') && getComputedStyle(e).visibility !== 'hidden';
  const all = (root, sel) => Array.from(root.querySelectorAll(sel)).filter(visible);
  const txt = e => clean(e.innerText || e.textContent || '');
  const label = s => /^По (?:текущему )?уроку$/i.test(s);
  const countLabels = e => all(e, 'div,span,p').filter(n => label(txt(n)) && !Array.from(n.children).some(c => label(txt(c)))).length;
  const meta = e => ({tag:e.tagName.toLowerCase(), classes:Array.from(e.classList).slice(0,16), title:clean(e.getAttribute('title')).slice(0,160), aria_label:clean(e.getAttribute('aria-label')).slice(0,160), data_state:clean(e.getAttribute('data-state')).slice(0,80)});
  const icons = e => all(e,'i,svg,[class*="status"],[class*="badge"],[class*="icon"],[title],[aria-label],[data-state]').slice(0,40).map(meta);
  const labels = all(document,'div,span,p').filter(e => label(txt(e)) && !Array.from(e.children).some(c => label(txt(c))));
  const rows = labels.slice(0,100).map(e => {
    const path=[];
    let p=e;
    for(let i=0;p && i<7;i++,p=p.parentElement) {
      const t=txt(p);
      if(t.length>350 || countLabels(p)>1) break;
      path.push({...meta(p),text:t,icons:icons(p)});
    }
    return {label:txt(e),path};
  });
  const submitted = /Вы отправили это домашнее задание на проверку учителю/i.test(document.body.innerText || '');
  const headings=all(document,'h1,h2,h3').map(txt).filter(Boolean).filter(t=>t.length<=200).slice(0,12);
  return {current_homework:{submitted_banner:submitted,headings},row_label_count:labels.length,rows,coverage:'rendered_dom_only'};
}'''


def keys(url):
    try:
        p=urlsplit(url)
    except ValueError:
        return None
    parts=p.path.strip('/').split('/')
    if p.scheme!='https' or p.hostname!='progressme.ru' or len(parts)!=4 or parts[0]!='classroom' or parts[2]!='homework' or not parts[1] or not parts[3]:
        return None
    def digest(value):
        return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return {'classroom_key':digest([p.hostname,parts[1]]),'homework_key':digest([p.hostname,parts[1],parts[3]])}


def page_kind(url):
    if keys(url):
        return 'homework'
    try:
        p=urlsplit(url)
    except ValueError:
        return 'other'
    if not url: return 'unavailable'
    if url=='about:blank':
        return 'blank'
    if p.scheme!='https' or p.hostname!='progressme.ru':
        return 'other'
    parts=p.path.strip('/').split('/')
    if parts[0]=='classroom':
        if len(parts)>2 and parts[2] in ('lesson','homework'):
            return parts[2]+'_unrecognized' if parts[2]=='homework' else 'lesson'
        return 'classroom'
    return 'progressme_other'


async def ask(prompt):
    return (await asyncio.to_thread(input, prompt)).strip().lower()


async def current_url(page):
    # Query the live main-frame URL, not the cached navigation event.
    try:
        return await asyncio.wait_for(page.main_frame.evaluate('() => location.href'), timeout=5)
    except Exception:
        return ""


async def choose_page(ctx):
    while True:
        pages=[page for page in ctx.pages if not page.is_closed()]
        urls=await asyncio.gather(*(current_url(page) for page in pages))
        candidates=[(page,url) for page,url in zip(pages,urls) if keys(url)]
        if len(candidates)==1:
            return candidates[0]
        print('Открытых вкладок:',len(pages),'Подходящих домашних заданий:',len(candidates))
        print('Типы страниц:', ', '.join(page_kind(url) for url in urls) or 'нет')
        if not candidates:
            print('Откройте домашнее задание в запущенном браузере. Если оно уже открыто, обновите страницу (Cmd+R).')
            if await ask('Enter — проверить снова; q — выйти: ')=='q': return None
            continue
        for i,(page,url) in enumerate(candidates,1):
            print(f'{i}. Домашнее задание (локальный ID {keys(url)["homework_key"][:8]})')
        action=await ask('Номер вкладки; Enter — обновить список; q — выйти: ')
        if action=='q': return None
        if action.isdigit() and 1<=int(action)<=len(candidates):
            return candidates[int(action)-1]


async def run():
    from playwright.async_api import async_playwright
    if not PROFILE.is_dir():
        raise SystemExit('Не найден сохранённый профиль: '+str(PROFILE))
    os.umask(0o077)
    async with async_playwright() as p:
        ctx=await p.chromium.launch_persistent_context(str(PROFILE),headless=False)
        try:
            if not ctx.pages: await ctx.new_page()
            if ctx.pages[0].url=='about:blank':
                await ctx.pages[0].goto('https://progressme.ru/',wait_until='domcontentloaded')
            if await ask('Откройте вкладку «Домашняя работа» в запущенном браузере. Enter — сохранить; q — выйти: ')=='q': return
            while True:
                selected=await choose_page(ctx)
                if selected is None: return
                page,url=selected
                identity=keys(url)
                if not identity or await current_url(page)!=url: continue
                try:
                    data=await page.main_frame.evaluate(JS)
                except Exception:
                    if await ask('Страница ещё загружается. Enter — повторить; q — выйти: ')=='q': return
                    continue
                if page.is_closed() or await current_url(page)!=url:
                    print('Маршрут изменился. Повторите выбор.')
                    continue
                if not data.get('row_label_count') and not data.get('current_homework',{}).get('submitted_banner'):
                    print('Список домашних заданий пока не обнаружен.')
                    if await ask('Enter — повторить после загрузки; q — выйти: ')=='q': return
                    continue
                report={**identity,**data}
                REPORT.parent.mkdir(parents=True,exist_ok=True)
                temp=REPORT.with_suffix('.tmp'); temp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); os.chmod(temp,0o600); temp.replace(REPORT)
                print('Отчёт сохранён:',REPORT)
                from publish_homework_activity import publish
                publish()
                return
        finally: await ctx.close()


def main():
    try: asyncio.run(run())
    except KeyboardInterrupt: pass

if __name__=='__main__': main()
