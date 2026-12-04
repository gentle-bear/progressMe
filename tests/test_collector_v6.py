import sys, tempfile, json, ast, re, asyncio
from pathlib import Path
from tools import progressme_collector_v6 as c
from playwright.async_api import async_playwright
from collections import Counter
from unittest import TestCase, main
import shutil
import pytest

URL='https://progressme.ru/classroom/123/homework/456'
HTML='''<h1>Lesson 12. France</h1><p>Вы отправили это домашнее задание на проверку учителю</p><p>Exercise: choose the correct word.</p><div class="homework-lesson-item"><div class="homework-lesson-block"><div>По текущему уроку</div><div>Lesson 12. France</div><span class="homework-lesson-status"><i class="iconedv-Hourglass">⌛</i></span></div></div><div class="homework-lesson-item"><div class="homework-lesson-block"><div>По уроку</div><div>1.3 Describing processes</div><span class="homework-lesson-status"><i class="iconedv-Done">✓</i></span></div></div>'''
# Real icons have CSS pseudo-elements, no text. Simulate that without collapsing their bounds.
HTML=HTML.replace('>⌛</i>',' style="display:inline-block;width:12px;height:12px"></i>').replace('>✓</i>',' style="display:inline-block;width:12px;height:12px"></i>')
# backend parser functions from existing installed patch, no DB needed for shape verification
from app.progressme_activity import parse_report

def sample_data():
    return {'url':URL,'rows':[{'title':'Lesson 12. France','label':'По текущему уроку','text':'По текущему уроку Lesson 12. France','icons':['iconedv-Hourglass']},{'title':'1.3 Describing processes','label':'По уроку','text':'По уроку 1.3 Describing processes','icons':['iconedv-Done']}],'card_count':2,'headings':['Lesson 12. France'],'submitted_banner':True}

class Tests(TestCase):
 def test_route(self):
    self.assertEqual(c.route(URL)['kind'],'homework'); self.assertIsNone(c.route('https://progressme.ru.evil.org/classroom/123/homework/456'))
 def test_status(self):
    self.assertEqual(c.status({'icons':['iconedv-Done','iconedv-Hourglass']}),'unknown'); self.assertEqual(c.status({'icons':[]}), 'unknown')
 def test_report(self):
    parsed=parse_report(c.report_for(c.route(URL),sample_data())); self.assertEqual([x['status'] for x in parsed['items']],['submitted','done_indicator'])
 def test_dedup(self):
    with tempfile.TemporaryDirectory() as d:
      p=Path(d); r=c.route(URL); data=sample_data(); self.assertEqual(c.publish_activity(r,data,p),'published'); self.assertEqual(c.publish_activity(r,data,p),'unchanged'); data['headings']=['other']; self.assertEqual(c.publish_activity(r,data,p),'unchanged')
 def test_shorter(self):
    with tempfile.TemporaryDirectory() as d:
      p=Path(d); r=c.route(URL); data=sample_data(); c.publish_activity(r,data,p); data['rows'].pop(); data['card_count']=1; self.assertEqual(c.publish_activity(r,data,p),'shorter_list_not_published')
 def test_bad_rows(self):
    d=sample_data(); d['rows'][0]['title']=''; self.assertIsNone(c.report_for(c.route(URL),d))
 def test_heading(self):
    d=sample_data(); self.assertEqual(c.active_title(d)['title'],'Lesson 12. France'); d['headings'].append(d['rows'][1]['title']); self.assertIsNone(c.active_title(d))
 def test_browser(self):
    async def run():
      async with async_playwright() as p:
        executable=shutil.which('chromium') or shutil.which('chromium-browser')
        if executable is None and not Path(p.chromium.executable_path).exists():
            pytest.skip('Install Playwright Chromium to run browser smoke test')
        browser=await p.chromium.launch(executable_path=executable,headless=True)
        page=await browser.new_page()
        from unittest.mock import patch
        original=c.route
        await page.set_content(HTML)
        patcher=patch.object(c,'route',side_effect=lambda u:original(URL if u=='about:blank' else URL.replace('/456','/789') if u=='about:blank#789' else u))
        patcher.start()
        self.addCleanup(patcher.stop)
        pair=await c.stable(page,expected='Lesson 12. France',classroom=c.route(URL)['classroom_key'],timeout=4)
        self.assertIsNotNone(pair)
        with tempfile.TemporaryDirectory() as d:
          changed,activity=c.capture_pair(pair,Path(d)); self.assertEqual(changed,['homework']); self.assertEqual(activity,'published'); self.assertEqual(c.local_summary(Path(d))['homework_with_title'],1)
        # exact title selector can navigate to a different homework in same class
        await page.evaluate('''() => {document.querySelectorAll('.homework-lesson-item')[1].onclick=()=>{location.hash='789'; document.querySelector('h1').innerText='1.3 Describing processes';};}''')
        t=page.locator('.homework-lesson-item:visible').get_by_text('1.3 Describing processes',exact=True)
        self.assertEqual(await t.count(),1); await t.click()
        result=await c.stable(page,expected='1.3 Describing processes',classroom=c.route(URL)['classroom_key'],timeout=4)
        self.assertIsNotNone(result); self.assertNotEqual(result[1][1]['homework_key'],c.route(URL)['homework_key'])
        await browser.close()
    asyncio.run(run())
if __name__=='__main__': main(verbosity=2)
