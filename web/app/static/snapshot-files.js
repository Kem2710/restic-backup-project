import {request, session} from './api.js';
import {el, append, icon, time, copyButton, note, notice, panel, empty, openDetails, toast} from './ui.js';

let selected=null, currentScope='';
const labels={file:'Tệp',dir:'Thư mục',symlink:'Liên kết tượng trưng'};
function pathNode(value){return el('span','path-text',value);}
function navigate(path,offset,change){const url=new URL(location.href);url.searchParams.set('path',path);history.replaceState(null,'',url);selected=null;change(offset);}
function action(label,callback,className='btn btn-outline-secondary'){const button=el('button',className,label);button.type='button';button.addEventListener('click',callback);return button;}
function confirmRestore(data,cap,item,onExpired){
  const mode=item?'selected':'all', key=crypto.randomUUID();
  const payload={snapshot_id:data.snapshot.id,confirmation_fingerprint:data.fingerprint,restore_mode:mode,selected_path:item?.path||null};
  openDetails('Xác nhận khôi phục dữ liệu',[
    ['Snapshot nguồn',pathNode(data.snapshot.id)],['Thời điểm bản sao',time(data.snapshot.time)],
    ['Phạm vi',item?pathNode(item.path):'Toàn bộ snapshot'],['Nơi nhận dữ liệu',pathNode(cap.restore_root)],
    ['Thư mục kết quả','Server tạo thư mục con web-restore-<UUID> mới, riêng cho yêu cầu này.']]);
  const host=document.querySelector('#detail-body');host.append(note('Không ghi đè nguồn. Đường dẫn tuyệt đối trong snapshot được tái tạo bên dưới thư mục kết quả; CLI chạy kiểm tra --verify.'));
  const status=el('div','backup-submit-status');status.setAttribute('role','status');
  const button=action('Xác nhận khôi phục',async()=>{
    if(button.disabled)return;button.disabled=true;button.textContent='Đang gửi yêu cầu…';status.replaceChildren();
    try{const auth=await session();const {payload:job}=await request('/api/jobs/restore',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':auth.csrf_token,'Idempotency-Key':key},body:JSON.stringify(payload)});location.assign(`/jobs?job=${encodeURIComponent(job.id)}`);}
    catch(error){if(error.status===401){onExpired();return;}status.append(notice('Chưa xác nhận được yêu cầu',error.message,true));const id=error.payload?.detail?.job_id;if(typeof id==='string'&&/^[a-f0-9-]{36}$/.test(id)){const link=el('a','text-button','Xem tác vụ hiện có');link.href=`/jobs?job=${encodeURIComponent(id)}`;status.append(link);}button.disabled=false;button.textContent='Thử gửi lại cùng yêu cầu';}
  },'btn btn-primary confirm-restore');host.append(status,button);
}
export async function filesView(signal,offset,limit,change,onExpired){
  const query=new URLSearchParams(location.search),reference=query.get('snapshot')||'',path=query.get('path')||'/';
  if(!reference)throw new Error('Chọn một snapshot từ danh sách trước khi xem file.');
  const params=new URLSearchParams({path,offset:String(offset),limit:String(limit)});
  const {payload:data}=await request(`/api/snapshots/${encodeURIComponent(reference)}/files?${params}`,{signal});
  const url=new URL(location.href);url.searchParams.set('snapshot',data.snapshot.id);history.replaceState(null,'',url);
  let cap;try{cap=(await request('/api/jobs/capabilities',{signal})).payload;}catch(error){if(error.status===401||error.name==='AbortError')throw error;cap={restore_enabled:false};}
  const key=`${data.snapshot.id}:${data.path}`;if(currentScope!==key){selected=null;currentScope=key;}
  const section=panel('Nội dung snapshot','Dữ liệu từ Restic, không phải filesystem nguồn hiện tại.','folder');section.node.classList.add('file-browser');
  const meta=append(el('div','snapshot-browser-meta'),append(el('div','table-action'),el('span','snapshot-id',data.snapshot.id.slice(0,12)),copyButton(data.snapshot.id)),el('span','',time(data.snapshot.time)));section.body.append(meta);
  const crumbs=el('nav','snapshot-breadcrumbs');crumbs.setAttribute('aria-label','Đường dẫn trong snapshot');crumbs.append(action('Gốc snapshot',()=>navigate('/',0,change),'text-button'));
  let prefix='';for(const part of data.path.split('/').filter(Boolean)){prefix+=`/${part}`;const target=prefix;crumbs.append(el('span','','/'),action(part,()=>navigate(target,0,change),'text-button'));}
  section.body.append(crumbs,el('div','repository-line path-text',data.path));
  const toolbar=el('div','file-browser-actions');if(data.parent)toolbar.append(action('Lên cấp trên',()=>navigate(data.parent,0,change)));
  const allowed=cap.restore_enabled&&cap.worker?.ready&&!cap.blocked&&cap.restore_root;
  let restoreSelected;
  if(cap.restore_enabled){
    const restoreAll=action('Khôi phục toàn bộ',()=>confirmRestore(data,cap,null,onExpired),'btn btn-backup restore-all');restoreAll.disabled=!allowed;restoreAll.dataset.disabled=String(!allowed);
    restoreSelected=action('Khôi phục mục đã chọn',()=>confirmRestore(data,cap,selected,onExpired),'btn btn-primary restore-selected');toolbar.append(restoreAll,restoreSelected);
  }
  const selection=el('div','selection-caption');selection.setAttribute('role','status');
  function updateSelection(){selection.replaceChildren(el('strong','','Mục đã chọn: '),selected?pathNode(selected.path):document.createTextNode('Chưa chọn'));if(restoreSelected){restoreSelected.disabled=!allowed||!selected;restoreSelected.dataset.disabled=String(restoreSelected.disabled);}}
  toolbar.append(selection);section.body.append(toolbar);updateSelection();
  if(!cap.restore_enabled)section.body.append(note('Khôi phục từ web chưa được bật. Bạn vẫn có thể duyệt nội dung snapshot.'));
  else if(!allowed)section.body.append(notice('Worker chưa sẵn sàng cho khôi phục',cap.blocked?'Cần đối chiếu tác vụ gián đoạn trước.':'Kiểm tra terminal worker và thư mục khôi phục trong settings.',true));
  if(!data.items.length)section.body.append(empty('Thư mục trống','Truy vấn thành công; không có mục trong trang này.','folder'));
  else{
    const table=el('table','table table-hover console-table files-table'),head=el('thead'),headRow=el('tr'),heads=['Tên mục','Loại','Kích thước','Thao tác'];for(const title of heads){const cell=el('th','',title);cell.scope='col';headRow.append(cell);}head.append(headRow);table.append(head);const body=el('tbody');
    for(const item of data.items){
      const row=el('tr'),label=el('label','file-choice'),radio=el('input','form-check-input');radio.type='radio';radio.name='snapshot-item';radio.value=item.path;radio.checked=selected?.path===item.path;radio.disabled=!['file','dir'].includes(item.type);radio.setAttribute('aria-label',`Chọn ${item.name}`);radio.addEventListener('change',()=>{selected=item;updateSelection();});label.append(radio,icon(item.type==='dir'?'folder':'list'),el('span','path-text',item.name));
      const actions=item.type==='dir'?action('Mở thư mục',()=>navigate(item.path,0,change),'text-button'):el('span','text-muted-custom',item.type==='file'?'Chọn để khôi phục':'Không chọn riêng loại mục này');
      [label,el('span','',labels[item.type]||'Mục khác'),el('span','',item.type==='file'&&Number.isFinite(item.size)?`${item.size.toLocaleString('vi-VN')} byte`:'—'),actions].forEach((node,index)=>{const cell=el('td');cell.dataset.label=heads[index];cell.append(node);row.append(cell);});body.append(row);
    }table.append(body);section.body.append(append(el('div','table-wrap'),table));
  }
  const pagination=el('div','pagination-bar'),controls=el('div','pagination-controls');pagination.append(el('span','',`${data.total} mục trong thư mục · Trang ${Math.floor(data.offset/data.limit)+1}`));
  for(const [label,newOffset,disabled] of [['Trang trước',Math.max(0,data.offset-data.limit),data.offset===0],['Trang sau',data.offset+data.limit,!data.has_more||data.offset+data.limit>100000]]){const button=action(label,()=>change(newOffset));button.disabled=disabled;button.dataset.disabled=String(disabled);controls.append(button);}pagination.append(controls);section.body.append(pagination);
  section.body.append(note(`Phân trang tại adapter sau khi đọc toàn cây snapshot. Giới hạn ${data.limits.output_bytes.toLocaleString('vi-VN')} byte và ${data.limits.max_nodes.toLocaleString('vi-VN')} mục; vượt giới hạn sẽ báo lỗi, không trả dữ liệu bị cắt.`));
  return section.node;
}
