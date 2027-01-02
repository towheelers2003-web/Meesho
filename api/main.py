import os

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional

import image_pipeline as P
import catalog_ai
import catalog_gen
import job
import upload_mgr
import status_mgr
import inventory_mgr
import orders_mgr
import returns_mgr
import finance_mgr
import analytics_mgr
import manager_mgr
import styles_mgr
import backup_mgr
import meesho_inv
import guard
from supa import Supa, SupaError

SUPABASE_URL = os.environ['SUPABASE_URL']
SUPABASE_ANON_KEY = os.environ['SUPABASE_ANON_KEY']
ORIGINS = [o.strip() for o in os.getenv('ALLOWED_ORIGINS', '').split(',') if o.strip()]

app = FastAPI(title='Meesho image engine')
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=['GET', 'POST'],
                   allow_headers=['Authorization', 'Content-Type'])


class ProcessRequest(BaseModel):
    product_id: str
    image_ids: Optional[List[str]] = None
    remover: str = 'grabcut'


@app.get('/health')
def health():
    return {'ok': True, 'removers': P.available_removers()}


@app.post('/process', status_code=202)
def process(req: ProcessRequest, background: BackgroundTasks, authorization: str = Header(default='')):
    if not authorization.startswith('Bearer '):
        raise HTTPException(401, 'Please sign in again.')
    supa = Supa(SUPABASE_URL, SUPABASE_ANON_KEY, authorization[7:])
    try:
        user = supa.user()
    except SupaError:
        raise HTTPException(401, 'Please sign in again.')
    _limit(user, 'photos')
    try:
        product, originals = job.prepare(supa, req.product_id, req.image_ids, req.remover)
    except job.JobError as e:
        raise HTTPException(400, str(e))
    except SupaError as e:
        raise HTTPException(502, 'Database error: ' + str(e))
    background.add_task(job.run_job, supa, user['id'], product, originals, req.remover)
    return {'accepted': len(originals)}


class IdentifyRequest(BaseModel):
    product_id: str
    fields: List[dict]


@app.post('/identify')
def identify(req: IdentifyRequest, authorization: str = Header(default='')):
    if not authorization.startswith('Bearer '):
        raise HTTPException(401, 'Please sign in again.')
    supa = Supa(SUPABASE_URL, SUPABASE_ANON_KEY, authorization[7:])
    try:
        user = supa.user()
    except SupaError:
        raise HTTPException(401, 'Please sign in again.')
    _limit(user, 'ai')
    try:
        return catalog_ai.identify(supa, user['id'], req.product_id, req.fields)
    except (catalog_ai.AIError) as e:
        raise HTTPException(e.status, str(e))
    except job.JobError as e:
        raise HTTPException(400, str(e))
    except SupaError as e:
        raise HTTPException(502, 'Database error: ' + str(e))


def _auth(authorization):
    if not authorization.startswith('Bearer '):
        raise HTTPException(401, 'Please sign in again.')
    supa = Supa(SUPABASE_URL, SUPABASE_ANON_KEY, authorization[7:])
    try:
        user = supa.user()
    except SupaError:
        raise HTTPException(401, 'Please sign in again.')
    return supa, user


class InspectRequest(BaseModel):
    category: str
    storage_path: str
    original_name: Optional[str] = None
    sheet: Optional[str] = None


@app.post('/templates/inspect')
def inspect_template(req: InspectRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    try:
        return catalog_gen.inspect_and_save(supa, user['id'], req.category, req.storage_path, req.original_name, req.sheet)
    except catalog_gen.GenError as e:
        raise HTTPException(e.status, str(e))
    except SupaError as e:
        raise HTTPException(502, 'Database error: ' + str(e))


class GenerateRequest(BaseModel):
    category: str
    product_ids: List[str]
    image_mode: str = 'none'


@app.post('/catalog/generate')
def generate_catalog(req: GenerateRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    try:
        return catalog_gen.generate(supa, user['id'], req.category, req.product_ids, req.image_mode)
    except catalog_gen.GenError as e:
        raise HTTPException(e.status, str(e))
    except SupaError as e:
        raise HTTPException(502, 'Database error: ' + str(e))


class QueueRequest(BaseModel):
    category: str
    product_ids: List[str]
    image_mode: str = 'none'


@app.post('/uploads/queue')
def uploads_queue(req: QueueRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    try:
        return upload_mgr.queue_batch(supa, user['id'], req.category, req.product_ids, req.image_mode)
    except catalog_gen.GenError as e:
        raise HTTPException(e.status, str(e))
    except SupaError as e:
        raise HTTPException(502, 'Database error: ' + str(e))


class ActionRequest(BaseModel):
    item_ids: List[str]
    action: str
    meesho_ref: Optional[str] = None
    note: Optional[str] = None


@app.post('/uploads/action')
def uploads_action(req: ActionRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    try:
        return upload_mgr.act(supa, user['id'], req.item_ids, req.action, req.meesho_ref, req.note)
    except catalog_gen.GenError as e:
        raise HTTPException(e.status, str(e))
    except SupaError as e:
        raise HTTPException(502, 'Database error: ' + str(e))


class ResultRequest(BaseModel):
    batch_id: str
    storage_path: str
    original_name: Optional[str] = None


@app.post('/uploads/import-result')
def uploads_import_result(req: ResultRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    try:
        return upload_mgr.import_result(supa, user['id'], req.batch_id, req.storage_path, req.original_name)
    except catalog_gen.GenError as e:
        raise HTTPException(e.status, str(e))
    except SupaError as e:
        raise HTTPException(502, 'Database error: ' + str(e))


class StatusRequest(BaseModel):
    product_id: str
    status: str
    meesho_text: Optional[str] = None
    reason: Optional[str] = None


class ProductRef(BaseModel):
    product_id: str


def _limit(user, bucket):
    try:
        guard.check(user['id'], bucket)
    except guard.RateLimited as e:
        raise HTTPException(429, str(e))


def _run(fn):
    try:
        return fn()
    except catalog_gen.GenError as e:
        raise HTTPException(e.status, str(e))
    except catalog_ai.AIError as e:
        raise HTTPException(e.status, str(e))
    except SupaError as e:
        raise HTTPException(502, 'Database error: ' + str(e))


@app.post('/status/set')
def status_set(req: StatusRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: status_mgr.set_status(supa, user['id'], req.product_id, req.status, req.meesho_text, req.reason))


@app.post('/status/check')
def status_check(req: ProductRef, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: status_mgr.check(supa, req.product_id))


@app.post('/status/suggest')
def status_suggest(req: ProductRef, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    _limit(user, 'ai')
    return _run(lambda: status_mgr.suggest(supa, req.product_id))


@app.get('/status/alerts')
def status_alerts(authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: {'alerts': status_mgr.alerts(supa)})


class MoveRequest(BaseModel):
    variant_id: str
    op: str
    qty: int
    reason: Optional[str] = None


@app.post('/inventory/move')
def inventory_move(req: MoveRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: inventory_mgr.move(supa, user['id'], req.variant_id, req.op, req.qty, req.reason))


class ThresholdRequest(BaseModel):
    variant_id: str
    low_stock_at: int


@app.post('/inventory/threshold')
def inventory_threshold(req: ThresholdRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: inventory_mgr.set_threshold(supa, req.variant_id, req.low_stock_at))


class BulkRequest(BaseModel):
    csv_text: str
    apply: bool = False


@app.post('/inventory/bulk')
def inventory_bulk(req: BulkRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: inventory_mgr.bulk(supa, user['id'], req.csv_text, req.apply))


@app.get('/inventory/report')
def inventory_report(group: str = 'product', authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: inventory_mgr.report(supa, group))


class OrderInspect(BaseModel):
    storage_path: str
    original_name: Optional[str] = None


@app.post('/orders/inspect')
def orders_inspect(req: OrderInspect, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: orders_mgr.inspect(supa, user['id'], req.storage_path, req.original_name))


class OrderImport(BaseModel):
    storage_path: str
    original_name: Optional[str] = None
    mapping: dict
    date_order: str = 'dmy'
    dry_run: bool = True


@app.post('/orders/import')
def orders_import(req: OrderImport, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: orders_mgr.import_orders(supa, user['id'], req.storage_path, req.mapping, req.date_order,
                                                 req.dry_run, req.original_name))


class OrderManual(BaseModel):
    order_ref: str
    sku: str
    qty: int = 1
    dispatch_by: Optional[str] = None


@app.post('/orders/manual')
def orders_manual(req: OrderManual, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: orders_mgr.add_manual(supa, user['id'], req.order_ref, req.sku, req.qty, req.dispatch_by))


class OrderAction(BaseModel):
    order_ids: List[str]
    action: str
    tracking_id: Optional[str] = None
    courier: Optional[str] = None


@app.post('/orders/action')
def orders_action(req: OrderAction, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: orders_mgr.act(supa, user['id'], req.order_ids, req.action, req.tracking_id, req.courier))


class OrderTracking(BaseModel):
    order_id: str
    tracking_id: str
    courier: Optional[str] = None


@app.post('/orders/tracking')
def orders_tracking(req: OrderTracking, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: orders_mgr.set_tracking(supa, user['id'], req.order_id, req.tracking_id, req.courier))


@app.get('/orders/alerts')
def orders_alerts(authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: {'alerts': orders_mgr.alerts(supa)})


@app.get('/orders/summary')
def orders_summary(date_from: Optional[str] = None, date_to: Optional[str] = None, category: Optional[str] = None,
                   authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: orders_mgr.summary(supa, date_from, date_to, category))


class ReturnCreate(BaseModel):
    order_ref: str
    sku: str
    qty: int
    kind: str
    reason: Optional[str] = None


@app.post('/returns/create')
def returns_create(req: ReturnCreate, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: returns_mgr.create(supa, user['id'], req.order_ref, req.sku, req.qty, req.kind, req.reason))


class ReturnRef(BaseModel):
    return_id: str


@app.post('/returns/receive')
def returns_receive(req: ReturnRef, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: returns_mgr.receive(supa, user['id'], req.return_id))


@app.post('/returns/cancel')
def returns_cancel(req: ReturnRef, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: returns_mgr.cancel(supa, user['id'], req.return_id))


class ReturnInspect(BaseModel):
    return_id: str
    good: int
    damaged: int
    lost: int


@app.post('/returns/inspect')
def returns_inspect(req: ReturnInspect, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: returns_mgr.inspect(supa, user['id'], req.return_id, req.good, req.damaged, req.lost))


@app.get('/returns/summary')
def returns_summary(authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: returns_mgr.summary(supa))


@app.post('/finance/inspect')
def finance_inspect(req: OrderInspect, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: finance_mgr.inspect(supa, user['id'], req.storage_path, req.original_name))


@app.post('/finance/import')
def finance_import(req: OrderImport, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: finance_mgr.import_statement(supa, user['id'], req.storage_path, req.mapping, req.date_order,
                                                     req.dry_run, req.original_name))


class PaymentManual(BaseModel):
    order_ref: str
    settlement_date: str
    net_amount: str
    gross_sale: Optional[str] = None
    deductions: Optional[str] = None
    refund: Optional[str] = None
    payment_ref: Optional[str] = None


@app.post('/finance/manual')
def finance_manual(req: PaymentManual, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: finance_mgr.add_manual(supa, user['id'], req.order_ref, req.settlement_date, req.net_amount,
                                               req.gross_sale, req.deductions, req.refund, req.payment_ref))


class ImportRef(BaseModel):
    import_id: str


@app.post('/finance/delete-import')
def finance_delete_import(req: ImportRef, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: finance_mgr.delete_import(supa, user['id'], req.import_id))


@app.get('/finance/compare')
def finance_compare(authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: finance_mgr.compare(supa))


@app.get('/finance/report')
def finance_report(group: str = 'day', date_from: Optional[str] = None, date_to: Optional[str] = None,
                   authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: finance_mgr.report(supa, group, date_from, date_to))


# ------------------------------------------------------------------ Phase 10: analytics
@app.get('/analytics/overview')
def analytics_overview(date_from: Optional[str] = None, date_to: Optional[str] = None, category: Optional[str] = None,
                       product_id: Optional[str] = None, group: str = 'day', authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: analytics_mgr.overview(supa, date_from or None, date_to or None, category or None,
                                               product_id or None, group))


@app.get('/analytics/export')
def analytics_export(date_from: Optional[str] = None, date_to: Optional[str] = None, category: Optional[str] = None,
                     product_id: Optional[str] = None, group: str = 'day', authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    ov = _run(lambda: analytics_mgr.overview(supa, date_from or None, date_to or None, category or None,
                                             product_id or None, group))
    return Response(content=analytics_mgr.to_xlsx(ov),
                    media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename="meesho-report.xlsx"'})


class ExpenseAdd(BaseModel):
    spent_on: str
    category: str
    amount: str
    note: Optional[str] = None


class ExpenseRef(BaseModel):
    expense_id: str


@app.post('/expenses/add')
def expenses_add(req: ExpenseAdd, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: analytics_mgr.add_expense(supa, user['id'], req.spent_on, req.category, req.amount, req.note))


@app.post('/expenses/delete')
def expenses_delete(req: ExpenseRef, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: analytics_mgr.delete_expense(supa, user['id'], req.expense_id))


# ------------------------------------------------------------------ Phase 11: AI Business Manager
class ManagerAsk(BaseModel):
    question: str
    history: Optional[List[dict]] = None


@app.get('/manager/summary')
def manager_summary(authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: manager_mgr.daily_summary(supa))


@app.get('/manager/explain')
def manager_explain(topic: str, authorization: str = Header(default='')):
    _auth(authorization)
    return _run(lambda: manager_mgr.explain(topic))


@app.post('/manager/ask')
def manager_ask(req: ManagerAsk, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    _limit(user, 'ai')
    return _run(lambda: manager_mgr.ask(supa, req.question, req.history))


# ------------------------------------------------------------------ Phase 13: styled photos
class StylesRequest(BaseModel):
    product_id: str
    styles: List[str]
    remover: str = 'grabcut'


@app.post('/styles/make')
def styles_make(req: StylesRequest, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    _limit(user, 'styles')
    return _run(lambda: styles_mgr.run(supa, user['id'], req.product_id, req.styles, req.remover))


# ------------------------------------------------------------------ backup
@app.get('/backup/export')
def backup_export(authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    _limit(user, 'backup')
    data, manifest = _run(lambda: backup_mgr.export(supa))
    return Response(content=data, media_type='application/zip',
                    headers={'Content-Disposition': 'attachment; filename="meesho-backup-%s.zip"' % manifest['made_on']})


# ------------------------------------------------------------------ Phase 14: Meesho inventory file
class InvFile(BaseModel):
    storage_path: str


class InvLink(BaseModel):
    storage_path: str
    meesho_product_id: str
    product_id: str


class InvUnlink(BaseModel):
    meesho_product_id: str


def _inv_bytes(supa, user, path):
    if not path.startswith(user['id'] + '/'):
        raise HTTPException(403, 'That file is not yours.')
    return supa.download('catalog-files', path)


@app.post('/meesho-inventory/preview')
def inv_preview(req: InvFile, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: meesho_inv.preview(supa, _inv_bytes(supa, user, req.storage_path)))


@app.post('/meesho-inventory/link')
def inv_link(req: InvLink, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: meesho_inv.link(supa, user['id'], _inv_bytes(supa, user, req.storage_path), req.meesho_product_id, req.product_id))


@app.post('/meesho-inventory/unlink')
def inv_unlink(req: InvUnlink, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    return _run(lambda: meesho_inv.unlink(supa, req.meesho_product_id))


@app.post('/meesho-inventory/fill')
def inv_fill(req: InvFile, authorization: str = Header(default='')):
    supa, user = _auth(authorization)
    data, summary = _run(lambda: meesho_inv.fill(supa, _inv_bytes(supa, user, req.storage_path)))
    return Response(content=data, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename="Inventory-Update-filled.xlsx"',
                             'X-Fill-Summary': '%d updated, %d same, %d not linked' % (len(summary['updated']), summary['already_same'], summary['not_linked'])})
