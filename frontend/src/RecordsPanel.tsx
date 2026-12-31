// Counts are scoped to the loaded pages. Failed reads never become zero totals.
import { useState } from 'react'
import type { Order, Refund } from './types'
import { money } from './api'
import { Icon } from './Icon'

export type Records = {
  orders: Order[]; refunds: Refund[]; ordersError?: string; refundsError?: string; changed: Set<string>
}

export function RecordsPanel({data, refresh, loading, select, disabled}: {
  data: Records; refresh: () => void; loading: boolean; select: (order: string) => void; disabled: boolean
}) {
  const [refunds,setRefunds] = useState(false)
  const [search,setSearch] = useState('')
  const error = refunds ? data.refundsError : data.ordersError
  const list = refunds ? data.refunds : data.orders
  const query = search.trim().toLowerCase()
  const rows = list.filter(row => row.order_id.toLowerCase().includes(query) ||
    ('product_name' in row ? row.product_name : row.refund_id).toLowerCase().includes(query))
  const delivered = data.orders.filter(row => row.delivery_status === 'DELIVERED').length
  return <section className="panel records" aria-label="Transaction ledger">
    <div className="heading">
      <div><h2>Transaction ledger</h2><p>Read-only PostgreSQL records</p></div>
      <button className="refresh" aria-label="Refresh records" disabled={loading}
        onClick={refresh}><Icon name="refresh"/>Refresh</button>
    </div>
    <div className="totals">
      <span>Orders loaded<b>{loading || data.ordersError ? '—' : data.orders.length}</b></span>
      <span>Delivered<b>{loading || data.ordersError ? '—' : delivered}</b></span>
      <span>Refunds loaded<b>{loading || data.refundsError ? '—' : data.refunds.length}</b></span>
    </div>
    <div className="tools">
      <div className="tabs">
        <button aria-pressed={!refunds} onClick={() => setRefunds(false)}>Orders</button>
        <button aria-pressed={refunds} onClick={() => setRefunds(true)}>Refunds</button>
      </div>
      <label className="search"><Icon name="search"/>
        <input type="search" aria-label="Search records" placeholder="Search records" value={search}
          onChange={e => setSearch(e.target.value)}/></label>
    </div>
    <div className="scroll" aria-busy={loading}>
      <table aria-label={refunds ? 'Refunds' : 'Orders'}>
        <thead><tr><th>{refunds ? 'Order ID' : 'Order / item'}</th>
          {refunds ? <th>Refund ID</th> : <><th className="tier">Tier</th><th>Shipment</th></>}
          <th className="amount">{refunds ? 'Amount' : 'Paid'}</th><th>Refund</th></tr></thead>
        <tbody>{!error && rows.map(row => {
          const posted = 'amount_paise' in row
          // The workflow can cancel a shipment before the refund is recorded.
          const status = posted ? '' : (row.shipment_status ?? row.delivery_status).toLowerCase()
          return <tr key={posted ? row.refund_id : row.order_id}
            className={data.changed.has((posted ? 'r' : 'o') + row.order_id) ? 'changed' : ''}>
            <td><button className="order-id" title="Fill refund review" disabled={disabled}
              onClick={() => select(row.order_id)}>{row.order_id}</button>
              {!posted && <small>{row.product_name}</small>}</td>
            {posted ? <td className="refund-id">{row.refund_id}</td> : <>
              <td className="tier">{row.tier.toLowerCase()}</td>
              <td><span className={'tag ' + status}>{status}</span></td>
            </>}
            <td className="amount">{money(posted ? row.amount_paise : row.paid_amount_paise,row.currency)}</td>
            <td>{row.refund_id ? <span className="tag recorded">Recorded</span> : '—'}</td>
          </tr>
        })}</tbody>
      </table>
      {error ? <div className="empty" role="status"><p>{error}</p>
        <button disabled={loading} onClick={refresh}>Try again</button></div>
        : !rows.length && <p className="empty">{loading ? 'Working' : query ? 'No matching records.' :
          refunds ? 'No refunds recorded.' : 'No orders found.'}</p>}
    </div>
    {!loading && !error && <p className="count">Showing {rows.length} of {list.length} loaded records (limit 200).</p>}
  </section>
}
