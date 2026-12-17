import { App as AntApp, Modal } from 'antd';
import { useState, useEffect, lazy } from 'react';
import { HashRouter, NavLink, Navigate, Route, Routes, useLocation } from 'react-router';
import { RouteBoundary } from './app/RouteBoundary';
import './showcase.css';

const Dashboard = lazy(() => import('./pages/DashboardPage').then(m=>({default:m.DashboardPage})));
const Reference = lazy(() => import('./pages/ReferencePage').then(m=>({default:m.ReferencePage})));
const Limits = lazy(() => import('./pages/LimitsPage').then(m=>({default:m.LimitsPage})));

const pages = [['/dashboard','Обзор'], ['/reference','Доходы и расходы'], ['/limits','Лимиты']];
function Workspace(){
 const [info,setInfo] = useState(false);
 const {pathname,search} = useLocation();
 const year = new URLSearchParams(search).get('year');
 const range = new URLSearchParams(search);
 for (const k of Array.from(range.keys())) if (!['year','quarter','month'].includes(k)) range.delete(k);
 useEffect(()=>{window.scrollTo(0,0);document.title=(pages.find(p=>p[0]===pathname)?.[1]??'Обзор')+' · Nova BI';},[pathname]);
 return <>
  <header className="top"><div className="bar">
    <div className="identity"><img width="34" height="34" alt="" src="/brand/nova.svg"/><strong>Nova BI</strong></div>
    <nav aria-label="Разделы">{pages.map(([to,name])=>
      <NavLink key={to} to={{pathname:to,search:to==='/limits'?(year?'?year='+year:''):range.toString()}}>{name}</NavLink>)}</nav>
    <div className="demo-tag"><span>Nova Industries · Вымышленные данные</span><button type="button" onClick={()=>setInfo(true)}>О демо</button></div>
  </div></header>
  <RouteBoundary><Routes>
    <Route path="/dashboard" element={<Dashboard/>}/>
    <Route path="/reference" element={<Reference/>}/>
    <Route path="/limits" element={<Limits/>}/>
    <Route path="*" element={<Navigate to="/dashboard?year=2026" replace/>}/>
  </Routes></RouteBoundary>
  <footer className="foot">Nova Industries · Вымышленные данные за 2024–2026 годы</footer>
  <Modal open={info} title="Демоверсия Nova BI" onCancel={()=>setInfo(false)} footer={null}>
    <p>Nova Industries — вымышленная компания с пятью площадками. Для примера собраны отчёты за три года. В декабре 2026 года данные предварительные.</p>
    <p><b>Обзор.</b> Выберите месяц, квартал или год. Нажмите на статью в таблице плана и факта, чтобы увидеть операции по площадкам.</p>
    <p><b>Доходы и расходы.</b> Посмотрите доли отдельных статей и скачайте отчёт за выбранный период в Excel.</p>
    <p><b>Лимиты.</b> Выберите дату и откройте статью, чтобы проверить расход бюджета по месяцам.</p>
    <p>Все отчёты рассчитаны заранее. Можно просматривать и скачивать данные. Регистрация и доступ к рабочей базе не требуются.</p>
  </Modal>
 </>;
}
export default function App(){
 return <HashRouter><AntApp><Workspace/></AntApp></HashRouter>;
}
