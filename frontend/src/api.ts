export type User={id:number;name:string;email:string;role:'seeker'|'owner'|'admin'}
export type Listing={id:number;owner_id:number;owner_name:string;title:string;description:string;city:string;locality:string;address:string;rent:number;deposit:number;room_type:string;gender:string;available_beds:number;amenities:string[];photos:string[];latitude:number|null;longitude:number|null;updated_at:string;availability_confirmed_at:string|null;availability_freshness:'fresh'|'stale'|'unknown';utilities_cost:number|null;food_cost:number|null;other_cost:number|null;verified:boolean;is_demo:boolean;status:string;distance_km?:number|null;match_score?:number;match_reasons?:string[]}
export type Conversation={id:number;listing_id:number;listing_title:string;other_name:string;other_user_id:number;blocked_by_me:boolean;interaction_blocked:boolean;last_message:string|null;updated_at:string}
export type Message={id:number;conversation_id:number;sender_id:number;sender_name:string;body:string;created_at:string}
export type Visit={id:number;listing_id:number;listing_title:string;seeker_name:string;owner_name:string;scheduled_at:string;note:string;status:string;created_at:string}
const base=import.meta.env.VITE_API_URL||'/api/v1';
export const SESSION_EXPIRED='rentease-session-expired'
export const getToken=()=>localStorage.getItem('rentease-token');
export async function api<T>(path:string,method='GET',body?:unknown):Promise<T>{
 const token=getToken();const headers:Record<string,string>={};if(token)headers.Authorization='Bearer '+token;
 if(body!==undefined&&!(body instanceof FormData))headers['Content-Type']='application/json';
 let r:Response;
 try{r=await fetch(base+path,{method,headers,body:body===undefined?undefined:body instanceof FormData?body:JSON.stringify(body)})}catch{throw new Error('Unable to reach RentEase. Check your connection and try again.')}
 if(r.status===401&&token&&getToken()===token&&!['/auth/login','/auth/register'].includes(path)){localStorage.removeItem('rentease-token');window.dispatchEvent(new Event(SESSION_EXPIRED))}
 if(!r.ok){let msg='Request failed. Please try again.';try{const x=await r.json();msg=typeof x.detail==='string'?x.detail:Array.isArray(x.detail)?x.detail.map((e:{msg:string})=>e.msg).join('; '):msg}catch{}throw new Error(msg)}
 return r.status===204?undefined as T:await r.json()
}
export const money=(n:number)=>'₹'+n.toLocaleString('en-IN');
export const formatDate=(s:string)=>new Date(s).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short'});

export type Campus={id:string;name:string;city:string;latitude:number;longitude:number;is_demo:boolean}
export type AdminStats={total_listings:number;active_listings:number;inactive_listings:number;suspended_listings:number;verified_listings:number;open_reports:number;total_reports:number;owners:number;seekers:number}
export type AdminReport={id:number;listing_id:number;reporter_id:number;reason:string;status:'open'|'resolved'|'dismissed';created_at:string;listing_title:string;reporter_name:string;listing_status:string}

export type RoommateProfile={enabled:boolean;city:string;budget_max:number|null;schedule:'early'|'late'|'flexible';cleanliness:'structured'|'relaxed'|'flexible';quiet:'quiet'|'social'|'flexible'}
export type RoommateMatch=Omit<RoommateProfile,'enabled'>&{profile_id:string;match_score:number;match_reasons:string[]}
export type OwnerAnalytics={total_listings:number;active_listings:number;available_beds:number;total_favorites:number;total_conversations:number;total_visits:number;pending_visits:number;accepted_visits:number;completed_visits:number;listings:{id:number;title:string;status:string;available_beds:number;favorites:number;conversations:number;visits:number;pending_visits:number;accepted_visits:number;completed_visits:number}[]}
export type AppNotification={id:number;kind:'message'|'visit_requested'|'visit_updated';message:string;conversation_id:number|null;visit_id:number|null;created_at:string;read_at:string|null}
