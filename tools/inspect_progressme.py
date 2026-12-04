"""Run locally, with your own session; no tokens, page content, or screenshots exported."""
import json
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    private=Path('.private'); private.mkdir(mode=0o700,exist_ok=True)
    context=p.chromium.launch_persistent_context(str(private/'progressme-browser'),headless=False)
    page=context.pages[0] if context.pages else context.new_page()
    page.goto('https://progressme.ru/')
    print('Войдите в свой аккаунт вручную. Откройте список учебников или урок. Не передавайте профиль браузера.')
    while True:
        cmd=input('Enter — вывести обезличенную структуру открытой страницы; q — выход: ')
        if cmd.lower()=='q': break
        page=context.pages[-1]
        # Only tag/role counts and attribute presence, not values, URLs, names or lesson content.
        summary=page.evaluate('''() => ({headings: document.querySelectorAll('h1,h2,h3').length, links:document.querySelectorAll('a').length, buttons:document.querySelectorAll('button,[role=button]').length, test_ids:document.querySelectorAll('[data-testid]').length, iframes:document.querySelectorAll('iframe').length, inputs:document.querySelectorAll('input').length})''')
        print(json.dumps({'host':urlsplit(page.url).hostname,'structure':summary},ensure_ascii=False,indent=2))
    context.close()
