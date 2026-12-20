import { useCallback, useEffect, useRef, useState } from 'react'
import { CheckCircle2, AlertTriangle, Building2, Flag, RefreshCw, Search, ShieldCheck, Users, X } from 'lucide-react'
import { api, Listing, AdminReport, AdminStats, money, formatDate } from './api'

export default function AdminDashboard({ notify }: { notify: (s: string) => void }) {
  const [tab, setTab] = useState<'listings' | 'reports'>('listings')
  const [stats, setStats] = useState<AdminStats | null>(null)
  const [listings, setListings] = useState<Listing[]>([])
  const [reports, setReports] = useState<AdminReport[]>([])
  const [query, setQuery] = useState('')
  const [listingStatus, setListingStatus] = useState('all')
  const [reportStatus, setReportStatus] = useState('open')
  const [loading, setLoading] = useState(true)
  const [pending, setPending] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [detail, setDetail] = useState<Listing | null>(null)
  const [page, setPage] = useState(0)
  const loadId = useRef(0)
  const pageSize = 50

  const load = useCallback(async () => {
    const id = ++loadId.current
    setLoading(true)
    setError('')
    try {
      const [summary, items] = await Promise.all([
        api<AdminStats>('/admin/stats'),
        tab === 'listings'
          ? api<Listing[]>('/admin/listings?' + new URLSearchParams({ search: query.trim(), status: listingStatus, limit:String(pageSize),offset:String(page*pageSize) }))
          : api<AdminReport[]>('/admin/reports?' + new URLSearchParams({ status: reportStatus, limit:String(pageSize),offset:String(page*pageSize) })),
      ])
      if (id !== loadId.current) return
      setStats(summary)
      if (tab === 'listings') setListings(items as Listing[])
      else setReports(items as AdminReport[])
    } catch (e) {
      if (id === loadId.current) setError((e as Error).message)
    } finally {
      if (id === loadId.current) setLoading(false)
    }
  }, [tab, query, listingStatus, reportStatus, page])
  useEffect(() => { void load() }, [load])
  useEffect(() => { if(!detail)return;const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')setDetail(null)};document.addEventListener('keydown',onKey);return()=>document.removeEventListener('keydown',onKey)},[detail])

  const updateListing = async (id: number, payload: { verified?: boolean; status?: 'active' | 'inactive' | 'suspended' }) => {
    setPending('listing-' + id)
    setError('')
    try {
      await api('/admin/listings/' + id, 'PATCH', payload)
      notify('Listing moderation updated.')
      await load()
    } catch (e) { setError((e as Error).message) }
    finally { setPending(null) }
  }
  const updateReport = async (id: number, status: 'resolved' | 'dismissed' | 'open') => {
    setPending('report-' + id)
    setError('')
    try {
      await api('/admin/reports/' + id, 'PATCH', { status })
      notify('Report marked ' + status + '.')
      await load()
    } catch (e) { setError((e as Error).message) }
    finally { setPending(null) }
  }

  return (
    <section className="page-section admin-page" aria-label="Administration dashboard">
      <div className="section-top">
        <div><span className="eyebrow green-text"><ShieldCheck size={14}/> TRUST &amp; SAFETY</span><h2>Administration</h2><p>Review property listings, manage visibility, and investigate reports.</p></div>
        <button className="btn outline small" onClick={load} disabled={loading}><RefreshCw size={16}/> Refresh</button>
      </div>
      <div className="stats-row admin-stats">
        {[
          { title: 'Total listings', value: stats?.total_listings, icon: Building2, detail: (stats?.active_listings ?? 0) + ' active' },
          { title: 'Verified listings', value: stats?.verified_listings, icon: ShieldCheck, detail: 'Reviewed properties' },
          { title: 'Open reports', value: stats?.open_reports, icon: Flag, detail: (stats?.total_reports ?? 0) + ' reports in total' },
          { title: 'Platform users', value: stats ? stats.seekers + stats.owners : undefined, icon: Users, detail: stats ? stats.owners + ' owners · ' + stats.seekers + ' seekers' : 'Loading' },
        ].map(({title, value, icon: Icon, detail}) => <div className="admin-stat" key={title}><Icon size={21}/><small>{title}</small><strong>{value ?? '—'}</strong><span>{detail}</span></div>)}
      </div>
      <div className="admin-panel">
        <div className="admin-toolbar">
          <div className="admin-tabs" role="group" aria-label="Moderation views">
            <button className={tab === 'listings' ? 'selected' : ''} aria-pressed={tab === 'listings'} onClick={() => {setPage(0);setTab('listings')}}><Building2 size={17}/> Listings</button>
            <button className={tab === 'reports' ? 'selected' : ''} aria-pressed={tab === 'reports'} onClick={() => {setPage(0);setTab('reports')}}><Flag size={17}/> Reports{(stats?.open_reports ?? 0) > 0 && <span className="tab-count">{stats?.open_reports}</span>}</button>
          </div>
          <div className="admin-filters">
            {tab === 'listings' ? <>
              <label className="admin-search"><Search size={17}/><input value={query} onChange={e => {setPage(0);setQuery(e.target.value)}} placeholder="Search listings..." aria-label="Search listings"/></label>
              <select value={listingStatus} onChange={e => {setPage(0);setListingStatus(e.target.value)}} aria-label="Listing status"><option value="all">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option><option value="suspended">Suspended</option></select>
            </> : <select value={reportStatus} onChange={e => {setPage(0);setReportStatus(e.target.value)}} aria-label="Report status"><option value="open">Open reports</option><option value="all">All reports</option><option value="resolved">Resolved</option><option value="dismissed">Dismissed</option></select>}
          </div>
        </div>
        {error ? <div className="error-banner" role="alert">{error}<button className="text-button" onClick={load}>Retry</button></div> : loading ? <p className="admin-state">Loading records…</p> : tab === 'listings' ? (
          listings.length === 0 ? <p className="admin-state">No listings match these filters.</p> :
          <div className="admin-table-wrap"><table className="admin-table"><thead><tr><th scope="col">Property</th><th scope="col">Owner</th><th scope="col">Monthly rent</th><th scope="col">Status</th><th scope="col">Review</th><th scope="col">Actions</th></tr></thead>
            <tbody>{listings.map(l => <tr key={l.id}>
              <td><button className="admin-title-button" onClick={()=>setDetail(l)}>{l.title}</button><small>{l.locality}, {l.city}</small>{l.is_demo && <span className="demo-tag">Demo listing</span>}</td>
              <td>{l.owner_name}</td><td>{money(l.rent)}</td><td><span className={'status ' + l.status}>{l.status}</span></td>
              <td><span className={'admin-review ' + (l.verified ? 'verified' : '')}>{l.verified ? <CheckCircle2 size={16}/> : <AlertTriangle size={16}/>} {l.verified ? 'Verified' : 'Unverified'}</span></td>
              <td><div className="admin-actions">
                <button className="btn outline small" disabled={pending !== null || l.is_demo || l.status==='suspended'} title={l.is_demo ? 'Demo properties cannot be verified' : l.status==='suspended' ? 'Restore the listing before verification' : undefined} onClick={() => {
                  if (l.verified || window.confirm('Have you verified this listing’s information? This marks the listing as verified, not the identity of the owner.')) void updateListing(l.id, { verified: !l.verified })
                }}>{l.verified ? 'Unverify' : 'Verify listing'}</button>
                {l.status === 'suspended' ? <button className="btn outline small" disabled={pending !== null} onClick={() => { if (window.confirm('Restore this listing to active visibility?')) void updateListing(l.id, { status: 'active' }) }}>Restore</button> :
                  <button className="btn outline small danger" disabled={pending !== null} onClick={() => { if (window.confirm('Suspend this listing? It will no longer appear in public searches.')) void updateListing(l.id, { status: 'suspended' }) }}>Suspend</button>}
              </div></td>
            </tr>)}</tbody></table></div>
        ) : reports.length === 0 ? <p className="admin-state">No {reportStatus === 'all' ? '' : reportStatus + ' '}reports found.</p> :
          <div className="admin-report-list">{reports.map(report => <article className="admin-report" key={report.id}>
            <div className="report-heading"><div><h3>{report.listing_title}</h3><small>Reported by {report.reporter_name} · {formatDate(report.created_at)}</small></div><span className={'status ' + report.status}>{report.status}</span></div>
            <p>{report.reason}</p>
            <div className="report-actions"><span className="muted">Listing: {report.listing_status}</span><div className="admin-actions">
              {report.status === 'open' ? <><button className="btn outline small" disabled={pending !== null} onClick={() => updateReport(report.id, 'dismissed')}>Dismiss</button><button className="btn green small" disabled={pending !== null} onClick={() => updateReport(report.id, 'resolved')}>Resolve</button></> : <button className="btn outline small" disabled={pending !== null} onClick={() => updateReport(report.id, 'open')}>Reopen</button>}
              <button className="text-button" onClick={() => { setPage(0); setQuery(report.listing_title); setListingStatus('all'); setTab('listings') }}>Review listing</button>
            </div></div>
          </article>)}</div>}
        {!loading&&!error&&(page>0||(tab==='listings'?listings.length:reports.length)>=pageSize)&&<div className="admin-pagination"><button className="btn outline small" disabled={page===0} onClick={()=>setPage(p=>p-1)}>Previous</button><span>Page {page+1}</span><button className="btn outline small" disabled={(tab==='listings'?listings.length:reports.length)<pageSize} onClick={()=>setPage(p=>p+1)}>Next</button></div>}
      </div>
      {detail&&<div className="modal-overlay" onMouseDown={e=>{if(e.target===e.currentTarget)setDetail(null)}}><section className="modal wide" role="dialog" aria-modal="true" aria-label="Listing review"><header className="modal-top"><h2>{detail.title}</h2><button className="icon-btn" aria-label="Close listing review" onClick={()=>setDetail(null)}><X/></button></header><div className="admin-detail">{detail.photos.length>0&&<div className="admin-gallery">{detail.photos.map((p,i)=><img key={i} src={p} alt={'Listing photo '+(i+1)}/>)}</div>}<p><strong>Owner:</strong> {detail.owner_name} · <strong>Rent:</strong> {money(detail.rent)}/month</p><p><strong>Address:</strong> {detail.address}, {detail.locality}, {detail.city}</p><p><strong>Room:</strong> {detail.room_type} · {detail.gender} · {detail.available_beds} available beds</p><p><strong>Amenities:</strong> {detail.amenities.join(', ')||'Not specified'}</p><p><strong>Description:</strong> {detail.description}</p>{detail.is_demo&&<p className="demo-tag">Demo listing · Not eligible for verification</p>}<p className="muted">A listing review is not independent proof of ownership or safety.</p>{detail.latitude!==null&&detail.longitude!==null&&<a className="text-button" target="_blank" rel="noopener noreferrer" href={'https://www.openstreetmap.org/?mlat='+detail.latitude+'&mlon='+detail.longitude+'#map=16/'+detail.latitude+'/'+detail.longitude}>Inspect location</a>}</div></section></div>}
      <p className="admin-footnote"><ShieldCheck size={15}/> Report decisions do not automatically change a listing’s visibility. Review the listing before taking separate moderation action.</p>
    </section>
  )
}
