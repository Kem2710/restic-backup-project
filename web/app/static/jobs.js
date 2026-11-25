import {assistantCard} from './ai.js';
import {request} from './api.js';
import {el, append, icon, time, age, badge, note, empty, panel, paths, copyButton, openDetails, notice, toast} from './ui.js';

const errors={configuration_busy:'Cấu hình đang được CLI khác sử dụng; chưa thay đổi.',unit_scope_changed:'Phạm vi hoặc phiên bản unit đã thay đổi. Cần kiểm tra và xác nhận lại.',preview_output_limit:'Kết quả xem trước vượt ngưỡng lưu hoặc chưa đầy đủ. Không dùng tập dữ liệu bị cắt.',configuration_changed:'Cấu hình đã thay đổi sau khi xếp hàng. Hãy xác nhận yêu cầu mới.',configuration_unavailable:'Chưa đọc được cấu hình server.',configuration_invalid:'CLI từ chối cấu hình hoặc quyền truy cập.',read_only:'Server đã chuyển sang chế độ chỉ xem.',repository_busy:'Kho đang bận hoặc có khóa Restic. Chờ và đối chiếu; không tự unlock.',wrong_password:'Mật khẩu kho không đúng. Kiểm tra file mật khẩu ở máy chủ.',repository_missing:'Kho chưa được khởi tạo hoặc đường dẫn chưa sẵn sàng.',unreadable_files:'Có file không đọc được; snapshot này chưa đầy đủ.',write_timeout:'Tác vụ vượt thời gian cho phép. Cần đối chiếu audit và kho.',worker_stopped:'Worker đã được dừng. Cần đối chiếu trước khi cho ghi tiếp.',worker_lost:'Worker cũ mất dấu kết quả. Không tự chạy lại.',process_interrupted:'Tiến trình tác vụ bị ngắt. Cần đối chiếu.',result_unverified:'Chưa đủ summary và audit khớp để xác minh kết quả.',unsafe_restore_target:'Đích khôi phục không an toàn, đã tồn tại hoặc bị thay đổi. Không ghi đè.',snapshot_or_selection_missing:'Snapshot hoặc mục đã chọn không còn tồn tại.',storage_error:'Không ghi được dữ liệu hoặc audit.',cli_failed:'CLI báo lỗi. Đối chiếu công cụ dòng lệnh trên máy chủ.'};
export const operationLabels={backup:'Sao lưu',restore:'Khôi phục',policy_update:'Đổi chính sách',schedule_install:'Cài lịch',schedule_update:'Đổi lịch',schedule_enable:'Bật lịch',schedule_disable:'Tắt lịch',check:'Kiểm tra cấu trúc kho',check_read_data:'Đọc toàn bộ dữ liệu kho',retention_preview:'Xem trước retention'};
export const workerLabels={idle:'Sẵn sàng',running:'Đang xử lý',blocked:'Cần đối chiếu tác vụ cũ',stopped:'Đã dừng',offline:'Chưa chạy',stale:'Mất heartbeat · Cần kiểm tra'};
let capability, submitting=false, confirmationKey, selectedFingerprint;
let identity, expired, detailId, detailState;
export function initializeJobs(getIdentity, onExpired){identity=getIdentity;expired=onExpired;}
export function clearJobs(){capability=null;detailId=null;detailState=null;confirmationKey=null;selectedFingerprint=null;document.querySelector('#backup-button').hidden=true;}
export async function getCapabilities(signal){
  const {payload}=await request('/api/jobs/capabilities',{signal});capability=payload;
  const button=document.querySelector('#backup-button');button.hidden=!(payload.enabled&&document.body.dataset.page==='dashboard');
  button.disabled=!payload.scope||!payload.worker.ready||payload.blocked;
  return payload;
}
export function workerNotice(data){
  const worker=data.worker;
  const node=notice(`Worker: ${workerLabels[worker.state]||'Chưa xác định'}`,data.blocked||worker.state==='blocked'?'Có tác vụ gián đoạn chưa được đối chiếu. Dừng worker và dùng review-job sau khi kiểm tra.':worker.ready?'Yêu cầu được lưu trong SQLite. Đóng trang hoặc đăng xuất không hủy tác vụ đã nhận.':worker.state==='stale'?'Heartbeat không còn mới; tiến trình tác vụ có thể vẫn đang chạy. Chưa nhận yêu cầu ghi mới.':'Mở terminal riêng chạy python -m app.manage worker. Chưa nhận yêu cầu ghi mới.',!worker.ready);
  if(worker.ready)node.classList.add('worker-ready');return node;
}
export function updateJobDetails(items){const job=items.find(item=>item.id===detailId);if(job&&job.state!==detailState&&document.querySelector('#detail-dialog').open)jobDetails(job);}
export function jobDetails(job){
  detailId=job.id;detailState=job.state;
  const summary=job.summary, diag=job.diagnostics;
  const values=[['Mã tác vụ',el('span','path-text',job.id)],['Trạng thái',badge(job.state)],['Snapshot ID',el('span','path-text',job.snapshot_id||(job.operation==='backup'||job.operation==='restore'?'Chưa xác định':'Tác vụ không tạo snapshot'))],['Mã CLI',job.cli_exit_code??'Chưa có'],['Người yêu cầu',job.requester],['Tạo lúc',time(job.created_at)],['Bắt đầu',time(job.started_at)],['Kết thúc',time(job.finished_at)],['Thời gian đã chạy',job.started_at?age((job.finished_at||Date.now()/1000)-job.started_at):'Chưa bắt đầu'],['Kho',el('span','path-text',job.repository)],['Cấu hình',el('span','path-text',job.config_file)],['Dấu vân tay cấu hình',el('span','path-text',job.fingerprint)],['Mã tương quan audit',el('span','path-text',job.correlation_id)],['Worker',el('span','path-text',job.worker_id||'Chưa nhận')],['Heartbeat gần nhất',time(job.heartbeat)]];
  if(job.error_code)values.push(['Kết quả cần chú ý',errors[job.error_code]||'Cần kiểm tra trên máy chủ.']);
  if(job.needs_review)values.push(['Đối chiếu','Cần quản trị viên đối chiếu bằng CLI; không tự chạy lại hoặc gỡ khóa.']);
  if(job.reviewed_at)values.push(['Đã ghi nhận đối chiếu',time(job.reviewed_at)]);
  if(summary)for(const [key,label] of [['total_files_processed','Số file đã xử lý'],['total_bytes_processed','Số byte đã xử lý'],['data_added','Số byte dữ liệu thêm'],['total_files','Số file trong phạm vi khôi phục'],['files_restored','Số mục đã khôi phục (gồm thư mục cha)'],['bytes_restored','Số byte đã khôi phục']])if(Number.isFinite(summary[key]))values.push([label,summary[key].toLocaleString('vi-VN')]);
  if(diag)values.push(['Chẩn đoán',diag.recovered_from_correlated_audit?'Kết quả khôi phục từ audit đúng mã tương quan.':`${diag.stdout_bytes??0} byte stdout · ${diag.stderr_bytes??0} byte stderr. ${diag.output_truncated?'Đầu ra vượt ngưỡng lưu; vẫn đọc hết và tìm summary. ':''}Không lưu log thô.`]);
  if(job.operation==='restore'){values.splice(3,0,['Chế độ',job.restore_mode==='all'?'Toàn bộ snapshot':'Một mục đã chọn'],['Mục đã chọn',el('span','path-text',job.selected_path||'Toàn bộ snapshot')],['Đích khôi phục',el('span','path-text',job.target_path)]);}
  if(job.parameters?.mode)values.push(['Chế độ kiểm tra',job.parameters.mode==='read_data'?'Đọc toàn bộ dữ liệu':'Kiểm tra cấu trúc']);
  if(job.before||job.after){
    const names={max_backup_age_hours:'Ngưỡng quá hạn (giờ)',keep_last:'Giữ bản gần nhất',keep_daily:'Giữ theo ngày',keep_weekly:'Giữ theo tuần',keep_monthly:'Giữ theo tháng',calendar:'Lịch',timer_enabled:'Timer bật',timer_active:'Timer hoạt động'};
    const display=value=>typeof value==='boolean'?(value?'Có':'Không'):value??'Chưa có';
    for(const key of new Set([...Object.keys(job.before||{}),...Object.keys(job.after||{})]))values.push([names[key]||key,`${display(job.before?.[key])} → ${display(job.after?.[key])}`]);
  }
  if(job.operation.startsWith('schedule_')||job.operation==='policy_update')values.push(['Mức xác nhận',job.state==='succeeded'?'Thay đổi đã áp dụng và đối chiếu kết quả.':job.state==='queued'||job.state==='running'?'Đã nhận yêu cầu; chưa xác nhận áp dụng.':'Thao tác chưa được xác nhận thành công.']);
  if(summary?.rollback)values.push(['Hoàn tác',summary.rollback==='complete'?'Đã xác minh về trạng thái trước':'Chưa xác minh; cần quản trị viên đối chiếu']);
  if(summary?.recovery_path)values.push(['Bản sao phục hồi unit',el('span','path-text',summary.recovery_path)]);
  if(job.operation==='retention_preview')values.push(['Phạm vi', 'Chỉ xem trước, chưa xóa dữ liệu · Nhóm máy + nguồn']);
  openDetails(`Chi tiết tác vụ ${(operationLabels[job.operation]||'quản trị').toLowerCase()}`,values,job.snapshot_id||job.id);
  if(job.operation==='retention_preview'&&job.state==='succeeded'){const link=el('a','btn btn-primary','Xem kết quả retention');link.href=`/retention-preview?job=${encodeURIComponent(job.id)}`;document.querySelector('#detail-body').append(link);}
  if(job.operation==='restore'){const copy=copyButton(job.target_path,'Sao chép đường dẫn kết quả','Đã sao chép đường dẫn kết quả.');copy.className='btn btn-outline-secondary copy-detail';copy.append(document.createTextNode(' Sao chép đường dẫn kết quả'));document.querySelector('#detail-body').append(copy);if(job.state!=='succeeded')document.querySelector('#detail-body').append(note('Thư mục có thể chưa đầy đủ khi tác vụ gián đoạn. Giữ kết quả để đối chiếu; không tự chạy lại.'));}
  document.querySelector('#detail-body').append(assistantCard(job));
  if(job.snapshot_id){const link=el('a','btn btn-primary','Xem danh sách Snapshot');link.href='/snapshots';document.querySelector('#detail-body').append(link);}
}
export function jobsView(data, changePage){
  const fragment=document.createDocumentFragment();fragment.append(workerNotice(data));
  const section=panel('Yêu cầu tác vụ từ web','Chỉ các yêu cầu gửi qua web. Nhật ký CLI và timer vẫn ở trang Nhật ký.','list');
  section.body.append(note(`${data.total} yêu cầu đã lưu · Không có phần trăm tiến độ; trạng thái và thời gian lấy từ worker.`));
  if(!data.items.length)section.body.append(empty('Chưa có yêu cầu từ web','Chạy worker với quyền được bật trên demo riêng, rồi gửi yêu cầu sao lưu, khôi phục hoặc bảo trì.','database'));
  else{
    const table=el('table','table table-hover console-table jobs-table'),head=el('thead'),row=el('tr'),heads=['Mã / người yêu cầu','Thời điểm','Trạng thái','Snapshot / chi tiết'];
    for(const label of heads){const th=el('th','',label);th.scope='col';row.append(th);}head.append(row);table.append(head);const body=el('tbody');
    for(const job of data.items){const tr=el('tr');
      const details=el('button','text-button','Xem chi tiết');details.type='button';details.addEventListener('click',async()=>{details.disabled=true;try{const {payload}=await request(`/api/jobs/${job.id}`);jobDetails(payload);}catch(error){if(error.status===401)expired();else toast(error.message);}finally{details.disabled=false;}});
      const id=append(el('div','table-action'),el('span','snapshot-id',job.id.slice(0,8)),copyButton(job.id));
      const snapshot=job.snapshot_id?append(el('div','table-action'),el('span','snapshot-id',job.snapshot_id.slice(0,12)),copyButton(job.snapshot_id)):el('span','text-muted-custom',job.operation==='backup'||job.operation==='restore'?'Chưa có snapshot':'Không tạo snapshot');
      const cells=[append(el('div'),id,el('small','',`${operationLabels[job.operation]||'Quản trị'} · ${job.requester}`)),append(el('div'),el('div','',time(job.created_at)),el('small','',job.started_at?`Đã chạy ${age((job.finished_at||Date.now()/1000)-job.started_at)}`:'Chưa bắt đầu')),append(el('div'),badge(job.state),job.needs_review?el('small','','Cần đối chiếu'):null),append(el('div'),snapshot,details)];
      cells.forEach((value,index)=>{const td=el('td');td.dataset.label=heads[index];td.append(value);tr.append(td);});body.append(tr);
    }table.append(body);section.body.append(append(el('div','table-wrap'),table));
  }
  const pagination=el('div','pagination-bar'),controls=el('div','pagination-controls');pagination.append(el('span','',`Hiển thị ${data.items.length?data.offset+1:0}–${data.offset+data.items.length} / ${data.total}`));
  for(const [label,nextOffset,disabled] of [['Trang trước',Math.max(0,data.offset-data.limit),!data.offset],['Trang sau',data.offset+data.limit,data.offset+data.limit>=data.total||data.offset+data.limit>10000]]){const button=el('button','btn btn-outline-secondary',label);button.type='button';button.disabled=disabled;button.dataset.disabled=String(disabled);button.addEventListener('click',()=>changePage(nextOffset));controls.append(button);}
  pagination.append(controls);section.body.append(pagination);fragment.append(section.node);return fragment;
}
export async function confirmBackup(){
  const trigger=document.querySelector('#backup-button');if(submitting)return;trigger.disabled=true;
  try{
    const cap=await getCapabilities();if(!cap.enabled||!cap.scope||!cap.worker.ready||cap.blocked){toast('Worker hoặc cấu hình chưa sẵn sàng. Hãy làm mới.');return;}
    confirmationKey=crypto.randomUUID();selectedFingerprint=cap.scope.fingerprint;
    openDetails('Xác nhận sao lưu ngay',[['Kho sẽ ghi',el('span','path-text',cap.scope.repository)],['Nguồn sẽ sao lưu',paths(cap.scope.sources)],['Thao tác','Tạo yêu cầu backup qua Bash CLI. Không khôi phục, dọn bản sao hoặc thay lịch.']]);
    const body=document.querySelector('#detail-body');body.append(note('Yêu cầu đã nhận sẽ tiếp tục chạy khi bạn đóng trang hoặc đăng xuất.'));
    const status=el('div','backup-submit-status');status.setAttribute('role','status');const button=append(el('button','btn btn-primary confirm-backup'),icon('database'),el('span','','Xác nhận sao lưu'));button.type='button';body.append(status,button);
    button.addEventListener('click',async()=>{
      if(submitting)return;submitting=true;button.disabled=true;button.lastChild.textContent='Đang gửi yêu cầu…';status.replaceChildren();
      try{
        const auth=await identity();const {payload}=await request('/api/jobs/backup',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':auth.csrf_token,'Idempotency-Key':confirmationKey},body:JSON.stringify({confirmation_fingerprint:selectedFingerprint})});
        toast('Đã lưu yêu cầu sao lưu.');location.assign(`/jobs?job=${encodeURIComponent(payload.id)}`);
      }catch(error){if(error.status===401){expired();return;}status.append(notice('Chưa xác nhận được yêu cầu',error.message,true));const id=error.payload?.detail?.job_id;if(typeof id==='string'&&/^[a-f0-9-]{36}$/.test(id)){const link=el('a','btn btn-outline-secondary','Xem tác vụ hiện có');link.href=`/jobs?job=${encodeURIComponent(id)}`;status.append(link);}button.lastChild.textContent='Thử gửi lại cùng yêu cầu';button.disabled=false;}
      finally{submitting=false;}
    });
  }catch(error){if(error.status===401)expired();else toast(error.message);}
  finally{trigger.disabled=!capability?.worker.ready||capability?.blocked;}
}
