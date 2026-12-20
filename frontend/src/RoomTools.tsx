import {useState} from 'react'
import {Calculator,CheckCircle2,Clock,GitCompareArrows,ShieldCheck,Trash2,X} from 'lucide-react'
import {Listing,money} from './api'

export function Freshness({listing}:{listing:Listing}){
 const freshness=listing.availability_freshness??'unknown'
 const label=freshness==='fresh'?'Recently confirmed':freshness==='stale'?'Needs reconfirmation':'Not yet confirmed'
 const date=listing.availability_confirmed_at?new Date(listing.availability_confirmed_at).toLocaleDateString('en-IN'):null
 return <div className={'freshness '+freshness}>{freshness==='fresh'?<CheckCircle2 size={14}/>:<Clock size={14}/>}<span>{label}{date&&<small> · {date}</small>}</span></div>
}

export function CompareToggle({listing,chosen,onToggle}:{listing:Listing,chosen:boolean,onToggle:()=>void}){
 return <button type="button" className={'btn outline small compare-toggle '+(chosen?'chosen':'')} aria-label={(chosen?'Remove from comparison: ':'Add to comparison: ')+listing.title} aria-pressed={chosen} onClick={onToggle}><GitCompareArrows size={16}/>{chosen?'Added to compare':'Compare'}</button>
}

export function CompareTray({rooms,onOpen,onRemove,onClear,busy}:{rooms:Listing[],onOpen:()=>void,onRemove:(id:number)=>void,onClear:()=>void,busy:boolean}){
 if(!rooms.length)return null
 return <section className="compare-tray" aria-label="Room comparison selection"><div className="compare-tray-summary"><GitCompareArrows size={23}/><div><strong>{rooms.length} of 3 rooms selected</strong><small>Choose at least two rooms to compare</small></div></div><div className="compare-chips">{rooms.map(l=><span key={l.id}>{l.title}<button className="icon-btn" aria-label={'Remove comparison room: '+l.title} disabled={busy} onClick={()=>onRemove(l.id)}><X size={15}/></button></span>)}</div><div className="compare-tray-actions"><button className="text-button" disabled={busy} onClick={onClear}>Clear comparison</button><button className="btn green small" disabled={rooms.length<2||busy} onClick={onOpen}>{busy?'Refreshing rooms…':'Compare rooms'}</button></div></section>
}

const optionalCost=(value:number|null|undefined)=>value==null?'Not provided':money(value)
export function Comparison({rooms,onRemove,onClear,onCost}:{rooms:Listing[],onRemove:(id:number)=>void,onClear:()=>void,onCost:(l:Listing)=>void}){
 const rows:{label:string,value:(l:Listing)=>React.ReactNode}[]=[
  {label:'Monthly rent',value:l=><strong>{money(l.rent)}</strong>},
  {label:'Security deposit',value:l=>money(l.deposit)},
  {label:'Utilities / month',value:l=>optionalCost(l.utilities_cost)},
  {label:'Food / month',value:l=>optionalCost(l.food_cost)},
  {label:'Other expenses / month',value:l=>optionalCost(l.other_cost)},
  {label:'Location',value:l=>l.locality+', '+l.city},
  {label:'Room type',value:l=>l.room_type},
  {label:'Occupancy',value:l=>l.gender},
  {label:'Vacancies',value:l=>l.available_beds+' beds'},
  {label:'Availability confirmed',value:l=><Freshness listing={l}/>},
  {label:'Amenities',value:l=>l.amenities.length?l.amenities.join(' · '):'None listed'},
  {label:'Listing verification',value:l=>l.verified?'Verified listing':'Not verified'},
  {label:'Budget estimate',value:l=><button className="btn outline small" onClick={()=>onCost(l)}><Calculator size={15}/> Calculate costs</button>},
 ]
 return <div className="comparison"><div className="comparison-top"><p>Compare listing details side by side. Availability and quoted costs should be confirmed directly with each owner.</p><button className="text-button" onClick={onClear}>Clear comparison</button></div>{rooms.length>0?<div className="comparison-scroll" tabIndex={0} aria-label="Scrollable room comparison table"><table><caption className="sr-only">Selected room features compared side by side</caption><thead><tr><th scope="col">Room details</th>{rooms.map(l=><th scope="col" key={l.id}><span>{l.title}</span>{l.is_demo&&<small className="demo-tag">Demo listing</small>}<button className="icon-btn" aria-label={'Remove comparison room: '+l.title} onClick={()=>onRemove(l.id)}><Trash2 size={15}/></button></th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.label}><th scope="row">{r.label}</th>{rooms.map(l=><td key={l.id}>{r.value(l)}</td>)}</tr>)}</tbody></table></div>:<p>No comparison rooms selected.</p>}</div>
}

const fields=[
 ['rent','Monthly rent (₹)'],
 ['utilities','Utilities (₹/month)'],
 ['food','Food (₹/month)'],
 ['travel','Travel (₹/month)'],
 ['other','Other expenses (₹/month)'],
 ['deposit','Security deposit (₹)']
] as const
type Field=typeof fields[number][0]
const asInput=(v:number|null|undefined)=>v==null?'':String(v)
function defaultCosts(listing:Listing):Record<Field,string>{return {rent:String(listing.rent),utilities:asInput(listing.utilities_cost),food:asInput(listing.food_cost),travel:'',other:asInput(listing.other_cost),deposit:String(listing.deposit)}}
export function MonthlyCalculator({listing}:{listing:Listing}){
 const [values,setValues]=useState(()=>defaultCosts(listing))
 const amount=(field:Field)=>Math.max(0,Number(values[field])||0)
 const monthly=amount('rent')+amount('utilities')+amount('food')+amount('travel')+amount('other')
 const moveIn=monthly+amount('deposit')
 const unknown=fields.filter(([field])=>values[field]==='').map(([,label])=>label.split(' (')[0])
 return <div className="monthly-calculator"><p className="muted">Estimate your living expenses for <strong>{listing.title}</strong>. Edit the owner's listed costs or enter your own budget. Costs are not payments or confirmed quotes.</p><div className="form-grid cost-grid">{fields.map(([field,label])=><label key={field}>{label}<input inputMode="numeric" type="number" min="0" step="1" max="100000000" placeholder="Not provided" value={values[field]} onChange={e=>{const value=e.target.value;if(value===''||(Number.isFinite(Number(value))&&Number(value)>=0&&Number(value)<=100000000&&Number.isInteger(Number(value))))setValues(v=>({...v,[field]:value}))}}/></label>)}</div><div className="cost-totals" aria-live="polite"><div><span>Estimated monthly total</span><strong data-testid="monthly-total">{money(monthly)}</strong></div><div><span>Estimated move-in budget</span><strong data-testid="move-in-total">{money(moveIn)}</strong><small>First month + security deposit</small></div></div>{unknown.length>0&&<p className="cost-caution">Not included in totals: {unknown.join(', ')}. Enter an estimate, or 0 if covered.</p>}<button className="text-button" onClick={()=>setValues(defaultCosts(listing))}>Reset to listing costs</button></div>
}

export function SafetyTips(){return <details className="safety-tips"><summary><ShieldCheck size={16}/> Stay safe while renting</summary><ul><li>Verify room details and visit in person before committing.</li><li>Never share passwords, OTPs, bank details or unnecessary identity documents.</li><li>Don't pay a viewing fee or deposit before checking the property and rental terms.</li><li>Keep conversations in RentEase, and report suspicious listings or block unwanted contacts.</li></ul></details>}
