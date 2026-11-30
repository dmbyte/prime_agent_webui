#!/usr/bin/env python3
"""Real Chromium, actual Admin markup/navigation/review rendering; synthetic API."""
import os
from pathlib import Path
import re
from playwright.sync_api import sync_playwright

root=Path(__file__).parent
source=(root/'app-v2.js').read_text()
functions='\n'.join(line for line in source.splitlines() if line.startswith((
    'const softwareUpdates=', 'function renderUpdateStatus(', 'function renderReleaseStatus(',
    'async function loadReleaseStatus(', 'async function startSoftwareUpdate(',
    'function renderCompatibilityReviews(', 'async function loadCompatibilityReviews(',
    'async function startCompatibilityReview(', 'for(const[kind,ui]of Object.entries(softwareUpdates))',
    'document.querySelectorAll(".tabs button")')))
# One template literal spans physical lines; select the complete renderer instead.
functions=re.sub(r'function renderCompatibilityReviews\(\).*?\n','',functions,flags=re.M)
start=source.index('function renderCompatibilityReviews(');end=source.index('async function loadCompatibilityReviews(',start)
functions=source[start:end]+functions
setup='''
const $=id=>document.getElementById(id);
let updateState={},releaseState={},activeUpdates=new Set(),compatibilityReviews={},requests=[];
const state={identity:{role:'admin'}},loadAdmin=async()=>{},loadFiles=async()=>{},loadUpdateStatus=async()=>{};
const releases={openshell:{checkedAt:'now',installed:'0.1.6',latestName:'v0.1.10',latestTag:'v0.1.10',available:true,blockedReason:'Requires reviewed Prime update'}};
let saved={};
async function request(url,options){requests.push({url,options});if(url==='/api/admin/releases')return {releases};
 if(url==='/api/admin/update-reviews'&&options?.method==='POST'){saved.openshell={kind:'openshell',installed:'0.1.6',target:'v0.1.10',status:'queued',message:'Waiting for existing work',disclaimer:'Advisory only'};return {review:saved.openshell}}
 if(url==='/api/admin/update-reviews')return {reviews:saved};throw Error('Unexpected operation: '+url)}
'''
html=re.sub(r'<script\b[^>]*>.*?</script>','',(root/'index.html').read_text(),flags=re.S)
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,**({'executable_path':os.environ['PRIME_TEST_CHROME']} if os.environ.get('PRIME_TEST_CHROME') else {}))
    page=browser.new_page(viewport={'width':1440,'height':1000})
    errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.set_content(html)
    page.add_style_tag(content=(root/'app-v2.css').read_text())
    page.add_script_tag(content=setup+functions)
    page.locator('[data-panel="settings"]').click()
    assert not page.locator('.update-controls').is_visible()
    page.locator('[data-panel="admin"]').click()
    page.locator('#reviewOpenshell').wait_for(state='visible')
    assert page.locator('#updateOpenshell').is_disabled()
    page.locator('#reviewOpenshell').click()
    assert page.locator('#openshellReviewStatus').inner_text().find('Waiting for existing work')>=0
    assert page.locator('#reviewOpenshell').is_disabled()
    page.evaluate("saved.openshell={...saved.openshell,status:'completed',model:'local Qwen',message:'Review complete',report:'<img src=x onerror=alert(1)> Test before upgrading',evidence:{coverage:'All intervening releases',releases:[]}};loadCompatibilityReviews()")
    assert '<img' in page.locator('#openshellReviewReport').inner_text()
    assert page.locator('#openshellReviewReport img').count()==0
    assert page.locator('#updateOpenshell').is_disabled()
    page.locator('[data-panel="settings"]').click()
    page.locator('[data-panel="admin"]').click()
    assert 'Test before upgrading' in page.locator('#openshellReviewReport').inner_text()
    page.evaluate("saved.openshell.stale=true;loadCompatibilityReviews()")
    assert 'OUTDATED' in page.locator('#openshellReviewStatus').inner_text()
    page.set_viewport_size({'width':600,'height':900})
    assert page.locator('#reviewOpenshell').is_visible()
    assert page.evaluate("requests.filter(r=>r.url==='/api/admin/update').length")==0
    assert not errors,errors
    browser.close()
print('PASS: Admin placement, Settings removal, review click/queue/result/stale states, literal model text, mobile width, unchanged upgrade gate')
