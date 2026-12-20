import {useLayoutEffect,useRef,type ReactNode} from 'react'
import {createPortal} from 'react-dom'
import {X} from 'lucide-react'

type DialogEntry={overlay:HTMLDivElement;panel:HTMLElement;previous:HTMLElement|null}
const dialogs:DialogEntry[]=[]
let oldOverflow=''
let oldRootInert=false

function syncDialogs(){
 const top=dialogs.at(-1)
 const root=document.getElementById('root')
 if(root)root.inert=top?true:oldRootInert
 for(const dialog of dialogs){
  const inactive=dialog!==top
  dialog.overlay.inert=inactive
  if(inactive)dialog.panel.setAttribute('aria-hidden','true')
  else dialog.panel.removeAttribute('aria-hidden')
 }
 document.body.style.overflow=top?'hidden':oldOverflow
}

function focusables(panel:HTMLElement){
 return Array.from(panel.querySelectorAll<HTMLElement>('a[href],button,input,select,textarea,summary,[tabindex],[contenteditable="true"]'))
  .filter(el=>el.tabIndex>=0&&!el.matches(':disabled,[aria-disabled="true"]')&&el.getClientRects().length>0&&!el.closest('[inert],[hidden],[aria-hidden="true"]'))
}

/** Shared dialog for keyboard and screen-reader users, including stacked dialogs. */
export default function Modal({title,close,children,wide=false,label=title,closeLabel='Close'}:{
 title:string;close:()=>void;children:ReactNode;wide?:boolean;label?:string;closeLabel?:string
}){
 const panel=useRef<HTMLElement>(null),overlay=useRef<HTMLDivElement>(null)
 const closeRef=useRef(close)
 closeRef.current=close
 useLayoutEffect(()=>{
  if(!panel.current||!overlay.current)return
  if(!dialogs.length){
   oldOverflow=document.body.style.overflow
   oldRootInert=document.getElementById('root')?.inert??false
  }
  const entry={overlay:overlay.current,panel:panel.current,previous:document.activeElement instanceof HTMLElement?document.activeElement:null}
  dialogs.push(entry)
  syncDialogs()
  // Start with the dialog itself, preserving its heading/context for assistive technology.
  entry.panel.focus({preventScroll:true})
  function handleKey(e:KeyboardEvent){
   if(dialogs.at(-1)!==entry)return
   if(e.key==='Escape'){
    e.preventDefault();e.stopPropagation();closeRef.current();return
   }
   if(e.key!=='Tab')return
   const controls=focusables(entry.panel)
   const first=controls[0],last=controls.at(-1)
   const active=document.activeElement
   if(!first||!last){e.preventDefault();entry.panel.focus();return}
   if(active===entry.panel||!active||!entry.panel.contains(active)){
    e.preventDefault();(e.shiftKey?last:first).focus()
   }else if(e.shiftKey&&active===first){
    e.preventDefault();last.focus()
   }else if(!e.shiftKey&&active===last){
    e.preventDefault();first.focus()
   }
  }
  document.addEventListener('keydown',handleKey,true)
  return()=>{
   document.removeEventListener('keydown',handleKey,true)
   const index=dialogs.indexOf(entry)
   const wasTop=dialogs.at(-1)===entry
   if(index>=0)dialogs.splice(index,1)
   syncDialogs()
   if(wasTop){
    const top=dialogs.at(-1)
    const previous=entry.previous
    if(previous?.isConnected&&(!top||top.panel.contains(previous))&&!previous.closest('[inert]'))previous.focus({preventScroll:true})
    else top?.panel.focus({preventScroll:true})
   }
  }
 },[])
 return createPortal(<div ref={overlay} className="modal-overlay" onMouseDown={e=>{if(e.target===e.currentTarget)closeRef.current()}}>
  <section ref={panel} className={'modal '+(wide?'wide':'')} role="dialog" aria-modal="true" aria-label={label} tabIndex={-1}>
   <header className="modal-top"><h2>{title}</h2><button type="button" className="icon-btn" aria-label={closeLabel} onClick={()=>closeRef.current()}><X/></button></header>
   {children}
  </section>
 </div>,document.body)
}
