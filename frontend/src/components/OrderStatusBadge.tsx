import React from 'react';
import { CheckCircle2, Truck, XCircle } from 'lucide-react';
import type { OrderInfo, OrderShippingStatus } from '../services/getUserGenerationsApi';

const shippingStatuses = {
  tracking_available: { label: 'Preparing to ship', color: 'bg-blue-100 text-blue-700', Icon: Truck },
  shipped: { label: 'Shipped', color: 'bg-blue-100 text-blue-700', Icon: Truck },
  out_for_delivery: { label: 'Out for delivery', color: 'bg-blue-100 text-blue-700', Icon: Truck },
  delivered: { label: 'Delivered', color: 'bg-green-100 text-green-700', Icon: CheckCircle2 },
} satisfies Record<OrderShippingStatus, { label: string; color: string; Icon: typeof Truck }>;

export function OrderStatusBadge({ order }: { order: Pick<OrderInfo, 'fulfilled' | 'cancelled' | 'shipping_status'> }) {
  const shippingStatus = order.shipping_status && shippingStatuses[order.shipping_status];
  const status = order.cancelled
    ? { label: 'Cancelled', color: 'bg-slate-100 text-slate-600', Icon: XCircle }
    : shippingStatus || (order.fulfilled
      ? { label: 'Fulfilled', color: 'bg-green-100 text-green-700', Icon: CheckCircle2 }
      : { label: 'Processing', color: 'bg-yellow-100 text-yellow-700', Icon: Truck });
  const Icon = status.Icon;

  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium ${status.color}`}>
      <Icon className="w-3.5 h-3.5" aria-hidden="true" /> {status.label}
    </span>
  );
}
