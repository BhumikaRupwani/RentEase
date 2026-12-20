import {useEffect,useRef} from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import {Listing,money} from './api'
export default function MapView({listings,onSelect,location}:{listings:Listing[],onSelect:(l:Listing)=>void,location?:{name:string,latitude:number,longitude:number}}){
 const ref=useRef<HTMLDivElement>(null)
 useEffect(()=>{
  if(!ref.current)return
  const map=L.map(ref.current,{zoomAnimation:false,fadeAnimation:false,markerZoomAnimation:false}).setView([21.1458,79.0882],12)
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'&copy; OpenStreetMap contributors'}).addTo(map)
  const bounds:L.LatLngExpression[]=[];
  listings.forEach(l=>{if(l.latitude==null||l.longitude==null)return;const pos:[number,number]=[l.latitude,l.longitude];bounds.push(pos);const icon=L.divIcon({className:'rent-map-pin',html:money(l.rent),iconSize:[74,32],iconAnchor:[37,16]});L.marker(pos,{icon}).addTo(map).on('click',()=>onSelect(l));})
  if(location){const pos:[number,number]=[location.latitude,location.longitude];bounds.push(pos);L.marker(pos,{icon:L.divIcon({className:'location-pin',html:'<span></span>',iconSize:[24,24],iconAnchor:[12,12]})}).addTo(map).bindTooltip(location.name,{permanent:false})}
  if(bounds.length>1)map.fitBounds(L.latLngBounds(bounds),{padding:[45,45],maxZoom:14,animate:false});else if(bounds.length===1)map.setView(bounds[0],14,{animate:false})
  return()=>{map.stop();map.remove()}
 },[listings,onSelect,location])
 return <div className="map-wrap"><div ref={ref} className="map"/><p>Map data from OpenStreetMap. Locations are provided by room owners. The highlighted location is your selected campus or search point.</p></div>
}
