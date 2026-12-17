'use client';

import { FormEvent, useEffect, useRef, useState } from 'react';
import { Brain, Clock3, MessageSquareText, Plus, Send, Sparkles, X } from 'lucide-react';

const API = process.env.NEXT_PUBLIC_API_URL || '/api';
type Customer = { id:string; name:string };
type Citation = { customer:string; content:string; source:string };
type ChatMessage = { id:string; role:'user'|'assistant'; content:string; citations?:Citation[]; created_at?:string };
type Conversation = {id:string;title:string;customer_id?:string|null;updated_at:string};
const newConversationId=()=>`chat_${typeof crypto!=='undefined'&&'randomUUID'in crypto?crypto.randomUUID():Date.now().toString(36)+Math.random().toString(36).slice(2)}`;

export function ChatWidget({customers}:{customers:Customer[]}){
 const [open,setOpen]=useState(false);const [conversationId,setConversationId]=useState('');const [messages,setMessages]=useState<ChatMessage[]>([]);const [conversations,setConversations]=useState<Conversation[]>([]);const [customerId,setCustomerId]=useState('');const [draft,setDraft]=useState('');const [busy,setBusy]=useState(false);const [error,setError]=useState('');const scroll=useRef<HTMLDivElement>(null);
 useEffect(()=>{if(!customers.length)return;const savedCustomer=window.localStorage.getItem('dealmind_chat_customer');setCustomerId(savedCustomer&&customers.some(c=>c.id===savedCustomer)?savedCustomer:'')},[customers]);
 useEffect(()=>{if(!open)return;const saved=window.localStorage.getItem('dealmind_chat_conversation');const id=saved||newConversationId();setConversationId(id);window.localStorage.setItem('dealmind_chat_conversation',id);void refreshConversations();void loadHistory(id)},[open]);
 useEffect(()=>{scroll.current?.scrollTo({top:scroll.current.scrollHeight,behavior:'smooth'})},[messages,open]);
 async function refreshConversations(){try{const r=await fetch(`${API}/chat`);if(r.ok){const x=await r.json();setConversations(x.conversations||[])}}catch{}}
 async function loadHistory(id:string){setError('');try{const r=await fetch(`${API}/chat/${encodeURIComponent(id)}`);if(!r.ok)throw new Error('Chat history could not be loaded.');const x=await r.json();setMessages(x.messages||[])}catch(e:any){setError(e.message)}}
 function startNew(){const id=newConversationId();setConversationId(id);window.localStorage.setItem('dealmind_chat_conversation',id);setMessages([]);setError('')}
 async function chooseConversation(id:string){setConversationId(id);window.localStorage.setItem('dealmind_chat_conversation',id);const selected=conversations.find(c=>c.id===id);const nextCustomer=selected?.customer_id||'';setCustomerId(nextCustomer);window.localStorage.setItem('dealmind_chat_customer',nextCustomer);await loadHistory(id)}
 async function send(e:FormEvent){e.preventDefault();const text=draft.trim();if(!text||busy)return;setBusy(true);setError('');try{const r=await fetch(`${API}/chat`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({conversation_id:conversationId||undefined,customer_id:customerId||null,message:text})});const x=await r.json();if(!r.ok)throw new Error(x.detail||'The assistant could not respond.');setConversationId(x.conversation_id);window.localStorage.setItem('dealmind_chat_conversation',x.conversation_id);setMessages(prev=>[...prev,...(x.messages||[])]);setDraft('');void refreshConversations()}catch(e:any){setError(e.message||'Could not reach the DealMind API.')}finally{setBusy(false)}}
 return <>
  {open&&<section className="dm-chat-panel" aria-label="DealMind AI chat">
   <header className="dm-chat-header"><div className="dm-chat-brand"><span><Brain size={17}/></span><div><b>DealMind assistant</b><small>Memory grounded · conversation history saved</small></div></div><div className="dm-chat-tools"><button title="New chat" onClick={startNew}><Plus size={16}/></button><button title="Close chat" onClick={()=>setOpen(false)}><X size={17}/></button></div></header>
   <div className="dm-chat-context"><label>Account context<select value={customerId} onChange={e=>{setCustomerId(e.target.value);window.localStorage.setItem('dealmind_chat_customer',e.target.value)}}><option value="">All accounts</option>{customers.map(c=><option value={c.id} key={c.id}>{c.name}</option>)}</select></label><label>Saved chats<select value={conversationId} onChange={e=>void chooseConversation(e.target.value)}><option value={conversationId}>Current conversation</option>{conversations.filter(c=>c.id!==conversationId).map(c=><option key={c.id} value={c.id}>{c.title}</option>)}</select></label></div>
   <div className="dm-chat-messages" ref={scroll}>
    {!messages.length&&<div className="dm-chat-welcome"><span><Sparkles size={20}/></span><h3>Ask about your customer history</h3><p>Search retained meeting notes, call history, objections, preferences, and commitments.</p><div className="dm-chat-prompts">{['What did the customer ask for on our last call?','Which commitments are still open?','What should I cover in the next conversation?'].map(q=><button key={q} onClick={()=>setDraft(q)}>{q}</button>)}</div></div>}
    {messages.map(m=><article key={m.id} className={'dm-chat-message '+m.role}><div className="dm-chat-bubble">{m.content}</div>{m.role==='assistant'&&!!m.citations?.length&&<div className="dm-chat-citations"><span><Brain size={12}/> Recalled {m.citations.length} memory and call-history notes</span>{m.citations.slice(0,3).map((c,i)=><small key={i}><b>{c.customer}</b> · {c.source}: {c.content}</small>)}</div>}{m.created_at&&<time><Clock3 size={10}/>{new Date(m.created_at).toLocaleString([], {month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})}</time>}</article>)}
    {busy&&<div className="dm-chat-working"><span/><span/><span/> Recalling customer context…</div>}{error&&<p className="dm-chat-error">{error}</p>}
   </div>
   <form className="dm-chat-compose" onSubmit={send}><textarea aria-label="Message DealMind" placeholder="Ask about a customer, call, or deal…" rows={2} value={draft} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();e.currentTarget.closest('form')?.requestSubmit()}}}/><div><small><Brain size={12}/> Replies cite saved account memory</small><button disabled={busy||!draft.trim()} aria-label="Send message"><Send size={15}/></button></div></form>
  </section>}
  <button className={'dm-chat-launcher '+(open?'is-open':'')} aria-label={open?'Close DealMind chat':'Open DealMind chat'} onClick={()=>setOpen(v=>!v)}>{open?<X size={20}/>:<><MessageSquareText size={19}/><span>Ask DealMind</span></>}</button>
 </>;
}
