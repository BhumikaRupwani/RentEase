import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

type Props={latitude:number|null;longitude:number|null;onChange:(latitude:number,longitude:number)=>void}
export default function MapPicker({latitude,longitude,onChange}:Props){
 const ref=useRef<HTMLDivElement>(null)
 const map=useRef<L.Map|null>(null)
 const marker=useRef<L.Marker|null>(null)
 const callback=useRef(onChange)
 callback.current=onChange
 const valid=latitude!==null&&longitude!==null&&Number.isFinite(latitude)&&Number.isFinite(longitude)&&Math.abs(latitude)<=90&&Math.abs(longitude)<=180
 useEffect(()=>{
  if(!ref.current)return
  const city:[number,number]=[21.1458,79.0882]
  const m=L.map(ref.current,{zoomAnimation:false,fadeAnimation:false,markerZoomAnimation:false}).setView(city,12)
  map.current=m
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'&copy; OpenStreetMap contributors'}).addTo(m)
  m.on('click',e=>callback.current(Number(e.latlng.lat.toFixed(6)),Number(e.latlng.lng.toFixed(6))))
  const resize=new ResizeObserver(()=>m.invalidateSize({animate:false}))
  resize.observe(ref.current)
  return()=>{resize.disconnect();marker.current=null;map.current=null;m.stop();m.remove()}
 },[])
 useEffect(()=>{
  const m=map.current
  if(!m)return
  if(!valid){marker.current?.remove();marker.current=null;return}
  const pos:[number,number]=[latitude!,longitude!]
  if(marker.current)marker.current.setLatLng(pos)
  else marker.current=L.marker(pos,{icon:L.divIcon({className:'location-pin',html:'<span></span>',iconSize:[24,24],iconAnchor:[12,12]})}).addTo(m)
  if(!m.getBounds().contains(pos))m.setView(pos,12,{animate:false})
 },[latitude,longitude,valid])
 return <div className="picker-wrap"><div ref={ref} className="picker-map" role="region" aria-label="Use map to choose a location"/><p className="map-help">Click a place on the map or enter coordinates directly. Map tiles require an internet connection.</p></div>
}
