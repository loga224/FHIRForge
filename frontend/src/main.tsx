import {useEffect, useRef, useState, type ReactNode} from 'react'
import {createRoot} from 'react-dom/client'
import {Activity, ArrowDownToLine, BookOpen, Braces, CircleAlert, CircleCheck, Clock3, Copy, Database, FileSearch, GitBranch, HeartPulse, Inbox, LayoutDashboard, ListChecks, Menu, Moon, RefreshCw, Send, Settings, ShieldCheck, Sun} from 'lucide-react'
import './style.css'

const navigation = [
  ['Overview', LayoutDashboard], ['Message Explorer', Inbox], ['HL7 Message Sender', Send],
  ['HL7 Parser', FileSearch], ['FHIR Transformation Workbench', Braces], ['Validation Centre', ShieldCheck],
  ['Routing and Destinations', GitBranch], ['Failed Message Queue', CircleAlert],
  ['FHIR Resource Explorer', Database], ['Audit Logs', ListChecks], ['Settings', Settings],
  ['Documentation and Help', BookOpen],
] as const
const types = ['ADT^A01','ADT^A04','ADT^A08','ORM^O01','ORU^R01']
type Row = {id:number; received:string; source:string; kind:string; control:string; status:string; transport:string; duration:number; error?:string; delivery_failures:number}
type Event = {id:number; time:string; event:string; detail:string; message_id:number}
type Delivery = {destination_id:number; name:string; status:string; attempts:number; http_status:number; error:string; updated:string}
type Resource = {resourceType:string; id:string}
type Detail = Row & {raw:string; ack:string; parsed:Segment[]|null; bundle:{entry:{resource:Resource}[]}|null; bundle_json:string|null; deliveries:Delivery[]; history:Event[]; duplicate_of:number|null}
type Segment = {segment:string; fields:{field:number; raw:string; repetitions:string[][][]}[]}
type DeliveryMode = 'collection'|'transaction'
type Destination = {id:number; name:string; enabled:boolean; url:string; mode:DeliveryMode}
type Stats = {received:number; transformed:number; failed:number; delivered:number; pending:number; duplicate:number; average_ms:number; delivery_failures:number; types:Record<string,number>}
type ResourceRow = {id:string; message_id:number; resource_type:string}
const tabs = ['Original HL7','Parsed structure','FHIR JSON','Validation','History','Delivery','ACK'] as const
type Tab = typeof tabs[number]
const tabByPage:Record<number,Tab> = {3:'Parsed structure',4:'FHIR JSON',5:'Validation'}
const date = (value:string) => new Date(value).toLocaleString()
const endpoint = 'http://127.0.0.1:8000/api/demo'

async function api<T>(path:string, options?:RequestInit):Promise<T> {
  const response = await fetch('/api'+path,options)
  if (!response.ok) {
    const body = await response.json().catch(()=>({}))
    throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? response.statusText))
  }
  return response.json()
}
function json(method:string, body:unknown) {
  return {method, headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)}
}
function Badge({value}:{value:string}) {
  return <span className={'badge '+value}>{value}</span>
}
function Empty({children}:{children:ReactNode}) {
  return <p className="empty">{children}</p>
}
function Code({value, format}:{value:string;format:'json'|'hl7'}) {
  return <pre className="code">{value.split(/\r\n|\r|\n/).map((line,index)=><div key={index}>
    {format==='hl7' ? line.split(/([|^~&])/).map((token,i)=><span key={i} className={i===0?'key':i%2?'delimiter':''}>{token}</span>) :
     line.split(/("(?:\\.|[^"\\])*"|\b(?:true|false|null|-?\d+(?:\.\d+)?)\b)/g).map((token,i)=><span key={i} className={i%2?(token.startsWith('"')?'key':'delimiter'):''}>{token}</span>)}
  </div>)}</pre>
}
function Grid({head,children}:{head:string[];children:ReactNode}) {
  return <div className="table"><table><thead><tr>{head.map(item=><th key={item}>{item}</th>)}</tr></thead><tbody>{children}</tbody></table></div>
}

function App() {
  const readPage = () => Math.max(0,navigation.findIndex(([label])=>encodeURIComponent(label)===location.hash.slice(1)))
  const [page,setPage]=useState(readPage),[dark,setDark]=useState(localStorage.getItem('forge-theme')==='dark')
  const [collapsed,setCollapsed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const [loading,setLoading]=useState(false),[epoch,setEpoch]=useState(0)
  const [stats,setStats]=useState<Stats>(),[rows,setRows]=useState<Row[]>([])
  const [query,setQuery]=useState(''),[status,setStatus]=useState(''),[kind,setKind]=useState(''),[offset,setOffset]=useState(0)
  const [detail,setDetail]=useState<Detail>(),[tab,setTab]=useState<Tab>(()=>tabByPage[readPage()]??'Original HL7')
  const [sample,setSample]=useState(types[0]),[raw,setRaw]=useState('')
  const [dest,setDest]=useState<Destination[]>([]),[destinationName,setDestinationName]=useState(''),[url,setUrl]=useState(endpoint)
  const [mode,setMode]=useState<DeliveryMode>('collection')
  const [receipts,setReceipts]=useState<{key:string;received:string}[]>([])
  const [events,setEvents]=useState<Event[]>([]),[resources,setResources]=useState<ResourceRow[]>([])
  const [settings,setSettings]=useState<Record<string,unknown>>({})
  const [copied,setCopied]=useState(false)
  const inspectorRef=useRef<HTMLElement>(null)
  const refresh = () => setEpoch(x=>x+1)

  useEffect(()=>{document.documentElement.dataset.theme=dark?'dark':'light';localStorage.setItem('forge-theme',dark?'dark':'light')},[dark])
  useEffect(()=>{inspectorRef.current?.scrollIntoView({block:'start'})},[detail?.id])
  useEffect(()=>{
    const update=()=>{const next=readPage();setPage(next);setDetail(undefined);setQuery('');setKind('');setStatus('');setOffset(0);setTab(tabByPage[next]??'Original HL7');setError('')}
    window.addEventListener('hashchange',update)
    return ()=>window.removeEventListener('hashchange',update)
  },[])
  useEffect(()=>{if(page===0){const timer=setInterval(refresh,8000);return ()=>clearInterval(timer)}},[page])
  useEffect(()=>{
    let active=true
    setLoading(true)
    const load=async()=>{
      if ([0,1,3,4,5,7].includes(page)) {
        const filter=new URLSearchParams({q:query,status:page===7?'queue':status,kind,limit:page===0?'8':'25',offset:String(offset)})
        const [data, metrics]=await Promise.all([api<Row[]>('/messages?'+filter),page===0?api<Stats>('/stats'):undefined])
        if(active){setRows(data);if(metrics)setStats(metrics)}
      } else if(page===6) {
        const [targets, accepted]=await Promise.all([api<Destination[]>('/destinations'),api<{key:string;received:string}[]>('/demo')])
        if(active){setDest(targets);setReceipts(accepted)}
      } else if(page===8) {
        const data=await api<ResourceRow[]>('/resources?'+new URLSearchParams({q:query,offset:String(offset),limit:'25'}))
        if(active)setResources(data)
      } else if(page===9) {
        const data=await api<Event[]>('/audit');if(active)setEvents(data)
      } else if(page===10) {
        const data=await api<Record<string,unknown>>('/settings');if(active)setSettings(data)
      }
    }
    load().catch(e=>{if(active)setError(e.message)}).finally(()=>{if(active)setLoading(false)})
    return ()=>{active=false}
  },[page,epoch,query,status,kind,offset])

  async function run(action:()=>Promise<void>) {
    setBusy(true);setError('')
    try {await action()} catch(e) {setError((e as Error).message)} finally {setBusy(false)}
  }
  function inspect(id:number,selected=tabByPage[page]??'Original HL7') {
    return run(async()=>{setDetail(await api<Detail>('/messages/'+id));setTab(selected)})
  }
  function submit(data:string|File) {
    return run(async()=>{
      if(typeof data!=='string' && data.size>262144) throw new Error('Maximum file size is 256 KiB.')
      const result=await api<Detail>('/messages',{method:'POST',headers:{'Content-Type':typeof data==='string'?'text/plain':'application/octet-stream'},body:data})
      setDetail(result);setTab(result.bundle?'FHIR JSON':'Validation');refresh()
    })
  }

  function messageTable() {
    return rows.length?<Grid head={['Control ID','Message type','Source','Status','Duration','Received']}>
      {rows.map(row=><tr key={row.id}><td><button className="text-button mono" onClick={()=>inspect(row.id)}>{row.control || 'Message '+row.id}</button></td>
        <td>{row.kind||'Unknown'}</td><td>{row.source||'Unknown'} <small>{row.transport}</small></td>
        <td><Badge value={row.status}/>{row.delivery_failures>0&&<small className="danger"> Delivery failed</small>}</td>
        <td>{row.duration} ms</td><td>{date(row.received)}</td></tr>)}</Grid>:<Empty>{loading?'Loading messages…':'No messages match this view.'}</Empty>
  }
  function pagination(count:number) {
    return <div className="actions"><button disabled={!offset||loading} onClick={()=>setOffset(Math.max(0,offset-25))}>Previous</button><span>Page {offset/25+1}</span><button disabled={count<25||loading} onClick={()=>setOffset(offset+25)}>Next</button></div>
  }
  function eventTable(items:Event[]) {
    return items.length?<Grid head={['Time','Event','Message','Details']}>{items.map(event=><tr key={event.id}><td>{date(event.time)}</td>
      <td><Badge value={event.event}/></td><td>{event.message_id?<button className="text-button" onClick={()=>inspect(event.message_id)}>#{event.message_id}</button>:'—'}</td>
    <td>{event.detail||'—'}</td></tr>)}</Grid>:<Empty>No events recorded.</Empty>
  }
  function inspector(item:Detail) {
    const fileValue=tab==='ACK'?item.ack:tab==='Original HL7'?item.raw:tab==='FHIR JSON'?item.bundle_json??'':''
    return <section className="panel inspector" ref={inspectorRef} aria-label="Message details">
      <div className="section-head"><div><h2>{item.kind||'Unknown HL7'} · {item.control||'#'+item.id}</h2>
        <p>{item.transport} · {date(item.received)} · {item.duration} ms</p></div><button onClick={()=>setDetail(undefined)}>Close detail</button></div>
      <div className="tabs" aria-label="Message detail">{tabs.map(item=><button key={item} className={tab===item?'selected':''} onClick={()=>{setTab(item);setCopied(false)}}>{item}</button>)}</div>
      {fileValue&&<div className="actions"><button onClick={()=>run(async()=>{await navigator.clipboard.writeText(fileValue);setCopied(true)})}><Copy size={15}/>{copied?'Copied':'Copy'}</button>
        <button onClick={()=>{const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([fileValue]));link.download='message-'+item.id+(tab==='FHIR JSON'?'.json':'.hl7');link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000)}}><ArrowDownToLine size={15}/>Download</button></div>}
      {fileValue&&<Code value={fileValue} format={tab==='FHIR JSON'?'json':'hl7'}/>}
      {tab==='FHIR JSON'&&!item.bundle&&<Empty>No Bundle was generated for this record.</Empty>}
      {tab==='Parsed structure'&&(item.parsed?<div className="segments">{item.parsed.map((segment,index)=><details key={index}><summary>{segment.segment} <small>{segment.fields.length} fields</small></summary>
        <Grid head={['Field','Raw value','Repetitions / components / subcomponents']}>{segment.fields.map(field=><tr key={field.field}><td>{segment.segment}-{field.field}</td><td className="mono">{field.raw||'—'}</td><td className="mono">{JSON.stringify(field.repetitions)}</td></tr>)}</Grid></details>)}</div>:<Empty>Segment parsing did not complete.</Empty>)}
      {tab==='Validation'&&<div className="validation"><Badge value={item.status}/><p>{item.error || (item.bundle?'Passed supported-subset HL7 checks, R4 model validation, and Bundle reference checks.':'Original submission already recorded.')}</p>
        {item.duplicate_of&&<button onClick={()=>inspect(item.duplicate_of!)}>Open original message</button>}
        {item.status==='failed'&&<button onClick={()=>{setRaw(item.raw.replace(/\r/g,'\n'));location.hash=encodeURIComponent(navigation[2][0])}}>Edit in sender</button>}</div>}
      {tab==='History'&&eventTable(item.history)}
      {tab==='Delivery'&&<>{item.deliveries.length?<Grid head={['Destination','Status','Attempts','HTTP','Error','Updated']}>
        {item.deliveries.map(delivery=><tr key={delivery.destination_id}><td>{delivery.name}</td><td><Badge value={delivery.status}/></td><td>{delivery.attempts}</td><td>{delivery.http_status??'—'}</td><td>{delivery.error??'—'}</td><td>{date(delivery.updated)}</td></tr>)}</Grid>:<Empty>No delivery attempts recorded.</Empty>}
        {item.bundle&&<button disabled={busy} onClick={()=>run(async()=>{setDetail(await api<Detail>('/messages/'+item.id+'/retry',{method:'POST'}));refresh()})}><RefreshCw size={15}/>Route or retry delivery</button>}</>}
    </section>
  }

  const metrics=stats?[
    ['Received',stats.received,Inbox],['Transformed',stats.transformed,Braces],['Validation failures',stats.failed,CircleAlert],
    ['Delivered',stats.delivered,CircleCheck],['Pending delivery',stats.pending,Clock3],['Duplicates',stats.duplicate,Copy],
    ['Delivery failures',stats.delivery_failures,GitBranch],['Mean processing',stats.average_ms+' ms',Activity]
  ] as const:[]
  return <div className={'shell '+(collapsed?'collapsed':'')}>
    <aside aria-label="Sidebar"><a className="brand" href="#Overview"><span><HeartPulse size={23}/></span><strong>FHIRForge<small>Integration console</small></strong></a>
      <nav>{navigation.map(([label,Icon],index)=><a key={label} href={'#'+encodeURIComponent(label)} aria-current={index===page?'page':undefined} aria-label={label} title={label}><Icon size={18}/><span>{label}</span></a>)}</nav>
      <div className="sidebar-foot"><span className="dot"/>Local workspace</div>
    </aside>
    <main><header><button className="icon" aria-label="Toggle sidebar" onClick={()=>setCollapsed(!collapsed)}><Menu size={20}/></button>
      <span className="breadcrumb">Workspace <span>/</span> {navigation[page][0]}</span><button className="icon theme" aria-label="Toggle theme" onClick={()=>setDark(!dark)}>{dark?<Sun size={19}/>:<Moon size={19}/>}</button></header>
      <div className="content">
        <div className="title"><div><h1>{page===0?'Integration overview':navigation[page][0]}</h1>
          {page===0&&<p>Transforming Healthcare Messages into Interoperable Data.</p>}</div>
          {page===0&&<a className="primary button" href="#HL7%20Message%20Sender"><Send size={16}/>Send message</a>}</div>
        {error&&<div className="alert" role="alert"><CircleAlert size={18}/>{error}<button onClick={()=>setError('')}>Dismiss</button></div>}
        {(busy||loading)&&<div role="status" className="loading"><RefreshCw size={14}/> {busy?'Working…':'Refreshing data…'}</div>}
        {page===0&&<><div className="metrics">{metrics.map(([label,value,Icon])=><div className="metric" key={label}><span>{label}<Icon size={17}/></span><strong>{value}</strong></div>)}</div>
          <section className="panel"><div className="section-head"><h2>Message mix</h2><button onClick={refresh}><RefreshCw size={15}/>Refresh</button></div>
            {stats&&Object.keys(stats.types).length?<div className="bars">{Object.entries(stats.types).map(([label,count])=><div key={label}><span>{label}</span><meter min={0} max={Math.max(...Object.values(stats.types))} value={count}>{count}</meter><strong>{count}</strong></div>)}</div>:<Empty>Send a synthetic HL7 message to populate this view.</Empty>}</section>
          <section className="panel"><div className="section-head"><h2>Recent activity</h2><a href="#Message%20Explorer">View messages</a></div>{messageTable()}</section></>}
        {[1,3,4,5,7].includes(page)&&<section className="panel"><div className="filters">
          <input aria-label="Search messages" placeholder="Search control ID or source" value={query} onChange={e=>{setQuery(e.target.value);setOffset(0)}}/>
          <select aria-label="Message type" value={kind} onChange={e=>{setKind(e.target.value);setOffset(0)}}><option value="">All message types</option>{types.map(type=><option key={type}>{type}</option>)}</select>
          {page!==7&&<select aria-label="Status" value={status} onChange={e=>{setStatus(e.target.value);setOffset(0)}}><option value="">All statuses</option>{['transformed','failed','duplicate'].map(item=><option key={item}>{item}</option>)}</select>}
          <button onClick={refresh}><RefreshCw size={15}/>Refresh</button></div>{messageTable()}{pagination(rows.length)}</section>}
        {page===2&&<section className="panel"><div className="filters"><select aria-label="Synthetic message type" value={sample} onChange={e=>setSample(e.target.value)}>{types.map(type=><option key={type}>{type}</option>)}</select>
          {[false,true].map(invalid=><button key={String(invalid)} disabled={busy} onClick={()=>run(async()=>{const data=await api<{raw:string}>('/samples/'+encodeURIComponent(sample)+'?invalid='+invalid);setRaw(data.raw.replace(/\r/g,'\n'))})}>{invalid?'Generate invalid':'Generate sample'}</button>)}
          <label className="button upload">Upload HL7<input type="file" accept=".hl7,.txt" disabled={busy} onChange={e=>{const file=e.target.files?.[0];if(file)void submit(file);e.target.value=''}}/></label></div>
          <label className="editor-label" htmlFor="editor">HL7 message</label><textarea id="editor" value={raw} onChange={e=>setRaw(e.target.value)} spellCheck={false} placeholder="Paste HL7 v2 text or generate a synthetic sample…"/>
          <div className="actions"><button className="primary" disabled={busy||!raw.trim()} onClick={()=>submit(raw)}><Send size={16}/>Submit message</button><button disabled={busy} onClick={()=>setRaw('')}>Clear</button></div>
          <p>Submit the same payload again to test duplicate detection. Corrections require a new MSH-10.</p></section>}
        {page===6&&<><section className="panel"><h2>Destinations</h2><p>Transaction mode is tested with an HTTP fixture. Use a FHIR R4 base URL that supports transaction, client-assigned IDs and update-as-create. PUT replaces the full resource.</p><Grid head={['Name','Endpoint','Mode','State','Action']}>{dest.map(item=><tr key={item.id}><td>{item.name}</td><td className="mono">{item.url}</td><td>{item.mode}</td><td><Badge value={item.enabled?'enabled':'disabled'}/></td><td><button disabled={busy} onClick={()=>run(async()=>{await api('/destinations/'+item.id,json('PATCH',{enabled:!item.enabled}));refresh()})}>{item.enabled?'Disable':'Enable'}</button></td></tr>)}</Grid>
          <form className="filters" onSubmit={e=>{e.preventDefault();void run(async()=>{await api('/destinations',json('POST',{name:destinationName,url,mode,enabled:false}));setDestinationName('');refresh()})}}>
            <input aria-label="Destination name" placeholder="Destination name" required maxLength={80} value={destinationName} onChange={e=>setDestinationName(e.target.value)}/>
            <input aria-label="Destination URL" type="url" required value={url} onChange={e=>setUrl(e.target.value)}/>
            <select aria-label="Delivery mode" value={mode} onChange={e=>setMode(e.target.value as DeliveryMode)}><option value="collection">Collection Bundle</option><option value="transaction">Transaction Bundle</option></select>
            <button type="button" onClick={()=>{setUrl(endpoint+'/failure');setDestinationName('Local HTTP 503 test');setMode('collection')}}>Use failure endpoint</button><button className="primary" disabled={busy}>Add destination</button></form></section>
          <section className="panel"><div className="section-head"><h2>Local delivery receipts</h2><button onClick={refresh}>Refresh</button></div>
            {receipts.length?<Grid head={['Idempotency key','Received']}>{receipts.map(item=><tr key={item.key}><td className="mono">{item.key}</td><td>{date(item.received)}</td></tr>)}</Grid>:<Empty>No Bundle has reached the local endpoint.</Empty>}</section></>}
        {page===8&&<section className="panel"><div className="filters"><input aria-label="Filter resource types" placeholder="Filter by resource type" value={query} onChange={e=>{setQuery(e.target.value);setOffset(0)}}/></div>
          {resources.length?<Grid head={['Type','Resource ID','Bundle']}>{resources.map(item=><tr key={item.id}><td>{item.resource_type}</td><td className="mono">{item.id}</td><td><button onClick={()=>inspect(item.message_id,'FHIR JSON')}>Inspect bundle</button></td></tr>)}</Grid>:<Empty>No matching FHIR resources.</Empty>}{pagination(resources.length)}</section>}
        {page===9&&<section className="panel"><div className="section-head"><h2>Latest audit events</h2><button onClick={refresh}>Refresh</button></div>{eventTable(events)}</section>}
        {page===10&&<section className="panel"><h2>Runtime configuration</h2><dl>{Object.entries(settings).map(([key,value])=><div key={key}><dt>{key.replaceAll('_',' ')}</dt><dd>{Array.isArray(value)?value.join(', '):String(value)}</dd></div>)}</dl><p>Change server settings in the environment and restart the application.</p></section>}
        {page===11&&<section className="panel help"><h2>Run a local demonstration</h2><ol><li>Enable the local demonstration destination in Routing and Destinations.</li><li>Generate and submit an ORU^R01 in the HL7 Message Sender.</li><li>Inspect the Observation and DiagnosticReport in FHIR JSON, then check Delivery for its HTTP receipt.</li><li>Resubmit the same payload to test duplicate detection, or generate an invalid sample to test validation.</li><li>Add and enable the failure endpoint to observe two HTTP 503 attempts and use Failed Message Queue to retry.</li></ol><p>FHIRForge supports a bounded HL7 v2.5 and v2.5.1 subset, with FHIR R4 model and reference checks. It uses original-mode MLLP ACKs and synthetic data.</p><a href="/docs" target="_blank" rel="noreferrer">Open Swagger API documentation</a></section>}
        {detail&&inspector(detail)}
      </div>
    </main>
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
