import React,{useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import './style.css';
import AgentPanel from './agent';

type Q={id:string,topic:string,prompt:string,options:string[]};
type A={id:number,title:string,completed:boolean,questions:Q[],generator:string};
type R={score:number,correct:number,total:number,feedback:{id:string,correct:boolean,correct_index:number,explanation:string}[]};
type Attempt={id:number,assessment_id:number,result:R&{technical?:boolean}};
const base='http://'+location.hostname+':8000/api';
async function api<T>(path:string,body?:unknown):Promise<T>{
 const r=await fetch(base+path,body===undefined?undefined:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 if(!r.ok)throw new Error(await r.text());return r.json();
}
const isDemo=(w:A)=>w.generator==='demo-bank';
function displayTitle(title:string){return title.replace(/^Diagnostic:\s*/i,'Диагностика: ').replace(/^Review:\s*/i,'Повторение: ')}
function App(){
 const [works,setWorks]=useState<A[]>([]),[attempts,setAttempts]=useState<Attempt[]>([]),[active,setActive]=useState<A|null>(null),[answers,setAnswers]=useState<Record<string,number>>({}),[result,setResult]=useState<R|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[tab,setTab]=useState<'agent'|'works'>('agent'),[loaded,setLoaded]=useState(false),[filter,setFilter]=useState<'all'|'ready'|'history'>('all'),[questionIndex,setQuestionIndex]=useState(0);
 async function load(){const [a,h]=await Promise.all([api<A[]>('/assessments'),api<Attempt[]>('/attempts')]);setWorks(a);setAttempts(h);setLoaded(true)}
 useEffect(()=>{let live=true;let timer:ReturnType<typeof setTimeout>;async function poll(){try{const [a,h]=await Promise.all([api<A[]>('/assessments'),api<Attempt[]>('/attempts')]);if(live){setWorks(a);setAttempts(h);setLoaded(true);setError('')}}catch(e){if(live)setError('Не удалось загрузить работы. Проверь подключение к EnglishLab.')}finally{if(live)timer=setTimeout(poll,30000)}}if(tab==='works'&&!active)void poll();return()=>{live=false;clearTimeout(timer)}},[tab,active]);
 function open(w:A){setQuestionIndex(0);setTab('works');setActive(w);setAnswers({});setResult(null);setError('');window.scrollTo({top:0})}
 function leave(next:'agent'|'works'){if(busy)return;if(active&&!result&&Object.keys(answers).length&&!window.confirm('Выйти из работы? Незавершённые ответы не сохранятся.'))return;setTab(next);setActive(null);setAnswers({});setResult(null);setError('');window.scrollTo({top:0})}
 async function openById(id:number){const a=await api<A[]>('/assessments');const w=a.find(x=>x.id===id);if(!w)throw new Error('Работа не найдена');setWorks(a);open(w)}
 const latest=new Map<number,Attempt>();for(const a of attempts){if(!a.result.technical&&(!latest.has(a.assessment_id)||latest.get(a.assessment_id)!.id<a.id))latest.set(a.assessment_id,a)}
 const real=works.filter(w=>!isDemo(w)),ready=real.filter(w=>!latest.has(w.id)),history=real.filter(w=>latest.has(w.id)),demo=works.filter(isDemo);
 async function submit(){if(!active||busy||result||!active.questions.every(q=>answers[q.id]!==undefined))return;setBusy(true);setError('');try{setResult(await api<R>(`/assessments/${active.id}/attempts`,{answers}));window.scrollTo({top:0});}catch(e){setError('Не удалось получить результат. Проверь историю работ перед повторной отправкой.')}finally{setBusy(false)}}
 function workRow(w:A,example=false){const a=latest.get(w.id);return <article className="work-row" key={w.id}><div><div className="row-title">{displayTitle(w.title)}</div><p>{a?'Последняя попытка · ':''}{example?'Демонстрационная работа':'Проверочная работа'}{a&&<> · <button className="text-link" onClick={()=>open(w)}>Повторить</button></>}</p></div><small>{w.questions.length} заданий</small><div className="row-end">{a?<span className="score">{a.result.score.toFixed(0)}%</span>:<button className="text-link" onClick={()=>open(w)}>Начать →</button>}</div></article>}
 const q=active?.questions[questionIndex];const answered=Object.keys(answers).length;
 return <><header className="app-header"><div className="head"><button className="brand" disabled={busy} onClick={()=>leave('agent')}>EnglishLab</button><nav aria-label="Основное меню"><button className={tab==='agent'?'selected':''} aria-current={tab==='agent'?'page':undefined} disabled={busy} onClick={()=>leave('agent')}>Сегодня</button><button className={tab==='works'?'selected':''} aria-current={tab==='works'?'page':undefined} disabled={busy} onClick={()=>leave('works')}>Работы</button></nav><span className="profile">Английский · A2–B1</span></div></header><main className="wrap">
  {error&&<p className="error" role="alert">{error}</p>}
  {tab==='agent'&&<AgentPanel base={base} onOpen={openById}/>}
  {tab==='works'&&!active&&<section className="works-panel"><div className="page-heading"><h2>Проверочные работы</h2><button className="quiet" onClick={()=>void load().catch(()=>setError('Не удалось обновить работы.'))}>Обновить</button></div>{!loaded?<p>Загрузка…</p>:<>
   <div className="tabs" aria-label="Фильтр работ">{(['all','ready','history'] as const).map((f,i)=><button key={f} aria-pressed={filter===f} className={filter===f?'selected':''} onClick={()=>setFilter(f)}>{['Все','Готовые','История'][i]}</button>)}</div>
   <div className="work-head"><span>Работа</span><span>Задания</span><span className="row-end">Результат</span></div>
   {filter!=='history'&&ready.map(w=>workRow(w))}{filter!=='ready'&&history.map(w=>workRow(w))}
   {!(filter==='ready'?ready.length:filter==='history'?history.length:real.length)&&<p className="empty">{filter==='history'?'Пока нет завершённых работ.':'Нет готовых работ.'}</p>}
   {demo.length>0&&<details className="secondary demo"><summary>Демонстрационные работы ({demo.length})</summary>{demo.map(w=>workRow(w,true))}</details>}
  </>}</section>}
  {tab==='works'&&active&&<section className="assessment"><button className="back" disabled={busy} onClick={()=>leave('works')}>← К работам</button>
   {result?<><h2>Результат проверки</h2><div className="result-banner"><strong>{result.score.toFixed(0)}%</strong><div>{result.correct} из {result.total} верных ответов<p>Результат сохранён.</p></div></div><h3>Разбор ответов</h3>{active.questions.map((q,i)=>{const f=result.feedback.find(x=>x.id===q.id);return <div className="review" key={q.id}><p>{i+1}. {q.prompt}</p><p className={f?.correct?'good':'error'}>Ваш ответ: {q.options[answers[q.id]]}{f?.correct?' — верно':f?' · верный ответ: '+q.options[f.correct_index]:''}</p>{f&&<p className="small muted">{f.explanation}</p>}</div>})}<button className="primary result-return" onClick={()=>leave('agent')}>К плану на сегодня →</button></>:<><h2>{displayTitle(active.title)}</h2><div className="qmeta"><span>Задание {questionIndex+1} из {active.questions.length}</span><span>Ответов: {answered}</span></div><progress className="track" value={answered} max={active.questions.length||1}/>
   {q?<fieldset key={q.id} disabled={busy}><legend>{q.prompt}</legend>{q.options.map((o,j)=><label className={'answer-option'+(answers[q.id]===j?' checked':'')} key={j}><input type="radio" name={q.id} checked={answers[q.id]===j} onChange={()=>setAnswers(a=>({...a,[q.id]:j}))}/><span>{o}</span></label>)}</fieldset>:<p>В работе нет заданий.</p>}
   <div className="quiz-actions"><button disabled={busy||questionIndex===0} onClick={()=>setQuestionIndex(i=>i-1)}>Назад</button>{questionIndex<active.questions.length-1?<button className="primary" disabled={busy||!q||answers[q.id]===undefined} onClick={()=>setQuestionIndex(i=>i+1)}>Далее →</button>:<button className="primary" disabled={busy||!q||!active.questions.every(q=>answers[q.id]!==undefined)} onClick={()=>void submit()}>{busy?'Сохраняем…':'Завершить проверку →'}</button>}</div></>}
  </section>}
 </main><footer className="foot"><span>EnglishLab</span><span>Персональная практика английского</span></footer></>
}
createRoot(document.getElementById('root')!).render(<App/>);
