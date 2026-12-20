export type User={id:number;name:string;email:string;role:'seeker'|'owner'}
export type Listing={id:number;owner_id:number;owner_name:string;title:string;description:string;city:string;locality:string;address:string;rent:number;deposit:number;room_type:string;gender:string;available_beds:number;amenities:string[];photos:string[];latitude:number|null;longitude:number|null;updated_at:string;verified:boolean;is_demo:boolean;status:string}
export type Conversation={id:number;listing_id:number;listing_title:string;other_name:string;last_message:string|null;updated_at:string}
export type Message={id:number;conversation_id:number;sender_id:number;sender_name:string;body:string;created_at:string}
export type Visit={id:number;listing_id:number;listing_title:string;seeker_name:string;owner_name:string;scheduled_at:string;note:string;status:string;created_at:string}
const base=import.meta.env.VITE_API_URL||'/api/v1';
export const getToken=()=>localStorage.getItem('rentease-token');
export async function api<T>(path:string,method='GET',body?:unknown):Promise<T>{
 const token=getToken();const headers:Record<string,string>={};if(token)headers.Authorization='Bearer '+token;
 if(body!==undefined&&!(body instanceof FormData))headers['Content-Type']='application/json';
 const r=await fetch(base+path,{method,headers,body:body===undefined?undefined:body instanceof FormData?body:JSON.stringify(body)});
 if(!r.ok){let msg='Request failed. Please try again.';try{const x=await r.json();msg=typeof x.detail==='string'?x.detail:Array.isArray(x.detail)?x.detail.map((e:{msg:string})=>e.msg).join('; '):msg}catch{}throw new Error(msg)}
 return r.status===204?undefined as T:await r.json()
}
export const money=(n:number)=>'₹'+n.toLocaleString('en-IN');
export const formatDate=(s:string)=>new Date(s).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short'});
