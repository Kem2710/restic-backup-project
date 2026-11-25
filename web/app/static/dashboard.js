import {aiView, initializeAI} from './ai.js';
import {initializeManagement, policyView, scheduleControls, retentionView} from './management.js';
import {filesView} from './snapshot-files.js';
import {initializeJobs, clearJobs, getCapabilities, jobsView, jobDetails, updateJobDetails, workerNotice, confirmBackup} from './jobs.js';
import {ApiError, report, request, session} from './api.js';
import {el, icon, append, text, time, age, stateLabel, badge, note, empty, panel, records, paths, copyButton, openDetails, notice, toast} from './ui.js';

const page=document.body.dataset.page;
const area=document.querySelector('#data-area'), noticeHost=document.querySelector('#query-notice');
const refreshButton=document.querySelector('#refresh-button'), updated=document.querySelector('#last-updated');
const auto=document.querySelector('#auto-refresh');
let inFlight=false, timer, expiryTimer, failures=0, ended=false, controller, csrfToken='', lastSuccess=null;
let jobActive=false, openedJob=false;
let offset=0, limit=10, activePageKey='', previousContent=false;
const cache=new Map(); // Chỉ bộ nhớ của trang hiện tại; không localStorage/token trong URL.

function setBusy(busy){
  refreshButton.disabled=busy;refreshButton.querySelector('.spinner-border').hidden=!busy;refreshButton.querySelector('.refresh-icon').hidden=busy;area.setAttribute('aria-busy',String(busy));
  area.querySelectorAll('.pagination-controls button, #page-size, .file-browser button, .management-action').forEach(node=>{node.disabled=busy||node.dataset.disabled==='true';});
}
function endSession(){
  if(ended)return;ended=true;clearTimeout(timer);clearTimeout(expiryTimer);controller?.abort();cache.clear();clearJobs();csrfToken='';area.replaceChildren();noticeHost.replaceChildren();document.querySelector('#detail-body').replaceChildren();document.querySelector('#detail-dialog').close();document.querySelector('#account-name').textContent='Tài khoản';
  location.replace('/login?expired=1');
}
function setSession(data){
  csrfToken=data.csrf_token;document.querySelector('#account-name').textContent=data.username;
  clearTimeout(expiryTimer);const delay=data.expires_at*1000-Date.now();if(delay<=0){endSession();return;}
  expiryTimer=setTimeout(endSession,Math.min(delay,2147483647));
}
function plan(){clearTimeout(timer);if(!ended&&!document.hidden&&auto.checked)timer=setTimeout(()=>load(),Math.min(300000,(page==='jobs'&&jobActive?5000:30000)*2**failures));}
function errorText(error){return error instanceof ApiError?error.message:'Không tải được dữ liệu. Vui lòng thử lại.';}
function showNotices(messages){noticeHost.replaceChildren(...messages);noticeHost.hidden=!messages.length;}
function successfulStamp(old=false){
  updated.replaceChildren(icon('clock'),document.createTextNode(`${old?'Dữ liệu cũ · ':'Đã cập nhật: '}${time(lastSuccess)}`));
}
function metric(label,value,description,glyph,color=''){
  const card=el('section','metric-card');card.append(append(el('div','metric-heading'),el('span','metric-label',label),append(el('span',`metric-icon ${color}`),icon(glyph))),value,el('p','metric-description',description));return card;
}
function valueNode(value,className=''){return el('div',`metric-value ${className}`,value);}
function snapshotSummary(snapshot,caption){
  const card=el('div','snapshot-summary');card.append(el('div','snapshot-caption',caption));
  if(!snapshot){card.append(el('span','text-muted-custom','Chưa có thông tin phù hợp.'));return card;}
  card.append(append(el('div','snapshot-id-row'),el('span','snapshot-id',snapshot.id.slice(0,12)),copyButton(snapshot.id)),append(el('div','snapshot-meta'),el('span','',time(snapshot.time)),el('span','',`Máy: ${text(snapshot.hostname)}`)));
  return card;
}
function calendarText(value){
  if(!value)return 'Chưa có';
  const rules=[...String(value).matchAll(/OnCalendar=([^;]+)\s*;/g)].map(match=>match[1].trim());
  const expressions=rules.length?rules:[String(value)];
  return expressions.map(rule=>{const daily=/^\*-\*-\* (\d{2}:\d{2}):00$/.exec(rule);return daily?`Hằng ngày lúc ${daily[1]}`:rule;}).join(' · ');
}
function subState(value){
  if(!value)return 'Chưa có';
  const known={dead:'Đã dừng',waiting:'Đang chờ',running:'Đang chạy',start:'Đang khởi chạy',exited:'Đã kết thúc',failed:'Thất bại'};
  return `${known[value]||'Trạng thái khác'} (${value})`;
}
const warningTitles={repository_unavailable:'Kho sao lưu chưa sẵn sàng',source_unavailable:'Có nguồn không đọc được',last_backup_incomplete:'Bản sao gần nhất chưa đầy đủ',last_backup_failed:'Tác vụ sao lưu gặp lỗi',backup_overdue:'Bản sao đã quá hạn',never_backed_up:'Chưa có bản sao đúng phạm vi',backup_unverified:'Chưa đủ bằng chứng sao lưu',audit_timestamp_anomaly:'Thời gian nhật ký bất thường',snapshot_timestamp_anomaly:'Thời gian snapshot bất thường',legacy_audit_unscoped:'Nhật ký cũ chưa đủ định danh',audit_malformed:'Nhật ký có bản ghi không hợp lệ',other_snapshot_scope:'Snapshot thuộc nguồn hoặc máy khác',systemd_unavailable:'Chưa đọc được lịch tự động',timer_not_waiting:'Lịch tự động chưa hoạt động',service_failed:'Lần chạy tự động gặp lỗi',timer_scope_unverified:'Cần đối chiếu phạm vi lịch'};
function overview(status,schedule){
  const fragment=document.createDocumentFragment();const fresh=status.freshness;
  const metrics=el('div','metrics-row');
  metrics.append(metric('Trạng thái kho',valueNode(stateLabel(status.repository.state),status.repository.accessible?'text-good':''),'Khả năng mở kho sao lưu hiện tại.','database','teal'));
  metrics.append(metric('Độ mới bản sao',valueNode(stateLabel(fresh.state),fresh.state==='overdue'?'text-warn':fresh.state==='fresh'?'text-good':''),`Ngưỡng ${fresh.max_backup_age_hours} giờ · Tuổi: ${age(fresh.age_seconds)}.`,'shield','teal'));
  metrics.append(metric('Backup đầy đủ gần nhất',valueNode(status.last_full_backup?time(status.last_full_backup.timestamp):'Chưa xác minh','time-value'),status.last_full_backup?'Có bằng chứng đúng kho, máy và nguồn.':'Chưa đủ bằng chứng để xác nhận bản sao đầy đủ.','clock'));
  const scheduler=schedule || status.systemd;
  metrics.append(metric('Lịch sao lưu',valueNode(stateLabel(scheduler?.timer?.state)),scheduler?.timer?.unit_file_state==='disabled'?'Timer đã tắt · Không có lịch đang chờ.':scheduler?.timer?.next_trigger?`Tiếp theo: ${time(scheduler.timer.next_trigger)}`:'Chưa xác định lần kích hoạt tiếp theo.','calendar','gold'));
  fragment.append(metrics);
  const columns=el('div','overview-columns');
  const sourcePanel=panel('Kho & nguồn dữ liệu','Các thư mục trong cấu hình đang được theo dõi.','folder');
  const count=el('span','count-chip',`${status.sources.length} nguồn`);sourcePanel.header.append(count);
  sourcePanel.body.append(el('div','repository-line path-text',status.scope.repository));
  const list=el('ul','source-list');
  for(const source of status.sources){const info=append(el('div','source-info'),el('span','path-text',source.path),el('small','',source.readable?'Sẵn sàng cho lần sao lưu tiếp theo':'Thư mục bị thiếu hoặc không có quyền đọc'));list.append(append(el('li'),append(el('span','folder-icon'),icon('folder')),info,badge(source.readable?'success':'incomplete',source.readable?'Đọc được':'Cần kiểm tra')));}
  if(!status.sources.length)sourcePanel.body.append(empty('Chưa có nguồn','Kiểm tra cấu hình bằng công cụ dòng lệnh.','folder'));else sourcePanel.body.append(list);
  const snapPanel=panel('Snapshot gần nhất','Bản ghi dữ liệu tại thời điểm sao lưu.','layers');
  const snapLink=el('a','section-link','Xem danh sách');snapLink.href='/snapshots';snapPanel.header.append(snapLink);
  snapPanel.body.append(snapshotSummary(status.latest_matching_snapshot,'Đúng máy & bộ nguồn hiện tại'),snapshotSummary(status.latest_snapshot,'Mới nhất trong toàn kho'));
  columns.append(sourcePanel.node,snapPanel.node);fragment.append(columns);
  const bottom=el('div','overview-bottom');
  const attention=panel('Cần chú ý','Thông tin giúp bạn đánh giá khả năng khôi phục.','alert');
  const attentionList=el('div','attention-list');
  for(const warning of status.warnings){
    const informational=['timer_scope_unverified','legacy_audit_unscoped','timer_not_waiting','other_snapshot_scope'].includes(warning.code);
    const serious=['last_backup_failed','service_failed','repository_unavailable','audit_malformed'].includes(warning.code);
    const item=el('article',`attention-item ${informational?'info':serious?'error':''}`);
    item.append(append(el('h3'),icon(informational?'info':'alert'),document.createTextNode(`${informational?'Lưu ý':serious?'Cần kiểm tra':'Cảnh báo'} · ${warningTitles[warning.code]||'Thông tin cần chú ý'}`)),el('p','',warning.message),el('span','action-hint',warning.action));attentionList.append(item);
  }
  if(!status.warnings.length)attentionList.append(append(el('article','attention-item info'),el('h3','','Không có cảnh báo trong báo cáo hiện tại'),el('p','','Tiếp tục kiểm tra và diễn tập khôi phục định kỳ.')));
  attention.body.append(attentionList);const activity=panel('Lần sao lưu & lịch chạy','Tách kết quả truy vấn khỏi kết quả sao lưu.','calendar');
  activity.body.append(records([
    ['Backup gần nhất',status.last_backup?badge(status.last_backup.result):'Chưa có bằng chứng'],
    ['Thời điểm',status.last_backup?time(status.last_backup.timestamp):'Chưa có'],
    ['Mã thoát backup',status.last_backup?.exit_code ?? 'Chưa có'],
    ['Bộ quản lý lịch',badge(scheduler?.manager)],
    ['Kết quả tác vụ tự động',badge(scheduler?.service?.state)],
    ['Lần chạy tiếp theo',time(scheduler?.timer?.next_trigger)],
  ]));activity.body.append(note('Có snapshot không đồng nghĩa sao lưu đầy đủ. Mã thoát 3 là sao lưu không đầy đủ.'));
  bottom.append(attention.node,activity.node);fragment.append(bottom);return fragment;
}
function scheduleView(data){
  const fragment=document.createDocumentFragment();fragment.append(append(el('div','schedule-intro'),icon('calendar'),append(el('div'),el('strong','','Lịch đặt thời điểm. Tác vụ thực hiện sao lưu.'),el('span','','Tác vụ từ timer nằm trong Nhật ký CLI/timer; yêu cầu từ web nằm trong Tác vụ.'))));
  const columns=el('div','schedule-columns');
  const timerPanel=panel('Bộ định lịch','Thông tin timer của tài khoản Ubuntu.','calendar');
  const timerData=data.timer;
  timerPanel.body.append(records([
    ['Bộ quản lý người dùng',badge(data.manager)],['Cài đặt timer',badge(timerData?.load_state)],
    ['Trạng thái bật/tắt',badge(timerData?.unit_file_state)],['Trạng thái hoạt động',badge(timerData?.active_state)],
    ['Trạng thái chi tiết',badge(timerData?.state)],['Trạng thái nội bộ',subState(timerData?.sub_state)],
    ['Lịch hiện tại',calendarText(timerData?.calendar)],
    ['Kích hoạt tiếp theo',time(timerData?.next_trigger)],['Kích hoạt gần nhất',time(timerData?.last_trigger)],
  ]));
  const servicePanel=panel('Tác vụ sao lưu','Thông tin service và kết quả được hệ thống ghi nhận.','server');
  const service=data.service;
  servicePanel.body.append(records([
    ['Cài đặt service',badge(service?.load_state)],['Kết quả ghi nhận',badge(service?.state)],
    ['Trạng thái hoạt động',badge(service?.active_state)],['Trạng thái nội bộ',subState(service?.sub_state)],
    ['Kết quả hệ thống lưu',service?.state==='not_run_in_current_manager'?'Chưa xác minh'+(service.result?` (Result: ${service.result})`:''):service?.result==='success'?badge('success'):text(service?.result,'Chưa có')],
    ['Mã thoát',service?.exit_code ?? 'Chưa có'],['Bắt đầu gần nhất',time(service?.last_start)],['Kết thúc gần nhất',time(service?.last_exit)],
  ]));servicePanel.body.append(note('Tác vụ chạy một lần rồi ngừng hoạt động có thể là bình thường. Không có mốc thời gian thì chưa xác minh được lần chạy trước.'));
  columns.append(timerPanel.node,servicePanel.node);fragment.append(columns);
  fragment.append(append(el('div','schedule-footnotes'),icon('info'),el('p','','Timer dùng chung cho tài khoản. Phần Phạm vi & điều khiển lịch bên dưới kiểm tra riêng định nghĩa và lệnh thực thi; trạng thái đang bật không đủ để xác minh phạm vi.')));return fragment;
}
function recordAction(action){return ({policy_update:'Đổi chính sách',schedule_install:'Cài lịch',schedule_update:'Đổi lịch',schedule_enable:'Bật lịch',schedule_disable:'Tắt lịch',check_read_data:'Đọc kiểm tra kho',retention_preview:'Xem trước retention',backup:'Sao lưu',init:'Khởi tạo kho',restore:'Khôi phục',retention:'Giữ/dọn bản sao',check:'Kiểm tra kho',stats:'Thống kê',configure:'Cấu hình',schedule:'Lịch chạy',snapshots:'Xem snapshot',ls:'Xem danh sách file',config:'Xem cấu hình'})[action]||'Tác vụ khác';}
function tableView(data,audit=false){
  const section=panel(audit?'Nhật ký tác vụ':'Các snapshot đã lưu',audit?'Gồm tác vụ từ dòng lệnh hoặc lịch chạy, không chỉ thao tác trên web.':'Xem bản ghi theo thời gian. Mở chi tiết để xem đầy đủ ID và đường dẫn.',audit?'list':'layers');
  section.node.querySelector('.panel-content').remove();
  const toolbar=el('div','table-toolbar');
  const windowMatch=/^current-log-last-(\d+)-lines$/.exec(data.scope);
  const countText=audit?`Cửa sổ log hiện tại${windowMatch?` · tối đa ${Number(windowMatch[1]).toLocaleString('vi-VN')} dòng`:''} · ${data.available} bản ghi khả dụng. Không phải toàn bộ lịch sử.`:`${data.available} snapshot trong kết quả truy vấn. Mới nhất hiển thị trước.`;
  toolbar.append(el('p','',countText));
  const selectLabel=el('label','page-size','Mỗi trang');const select=el('select','form-select form-select-sm');select.id='page-size';
  for(const number of [10,25,50]){const option=el('option','',number);option.value=number;option.selected=number===limit;select.append(option);}selectLabel.append(select);toolbar.append(selectLabel);section.node.append(toolbar);
  select.addEventListener('change',()=>{limit=Number(select.value);offset=0;load();});
  if(!data.items.length)section.node.append(empty(audit?'Chưa có nhật ký trong trang này':'Chưa có snapshot trong trang này',audit?'Cửa sổ hiện tại có thể trống hoặc nhật ký đã xoay vòng. Không thể kết luận chưa từng sao lưu.':'Kiểm tra kho và cấu hình bằng công cụ dòng lệnh. Trang này không tạo bản sao mới.',audit?'list':'layers'));
  else {
    const table=el('table','table table-hover console-table'), caption=el('caption','visually-hidden',audit?'Nhật ký tác vụ trong cửa sổ hiện tại':'Danh sách snapshot trong kho');table.append(caption);
    const heads=audit?['Thời gian','Tác vụ','Kết quả','Mã / thời lượng','Chi tiết']:['Snapshot ID','Thời điểm','Máy chủ','Thư mục nguồn','Chi tiết'];
    // Widths use CSS classes, not untrusted inline styles (strict CSP).
    table.classList.add(audit?'audit-table':'snapshot-table');
    const head=el('thead'), headRow=el('tr');heads.forEach((h,i)=>{const th=el('th',`col-${i}`,h);th.scope='col';headRow.append(th);});head.append(headRow);table.append(head);
    const body=el('tbody');
    for(const row of data.items){
      const tr=el('tr');let cells;
      if(audit){
        const action=append(el('div'),el('div','',recordAction(row.action)),el('small','',row.phase==='start'?'Bắt đầu':row.phase==='end'?'Kết thúc':'Chưa rõ giai đoạn'));
        cells=[el('div','',time(row.timestamp)),action,badge(row.result,row.phase==='start'?'Đã bắt đầu':undefined),append(el('div'),el('div','',`Mã ${row.exit_code}`),el('small','',`Thời lượng: ${age(row.duration_seconds)}`))];
      }else{
        const idCell=append(el('div','table-action'),el('span','snapshot-id',row.id.slice(0,12)),copyButton(row.id));
        cells=[idCell,el('div','',time(row.time)),el('div','',row.hostname),paths(row.paths)];
      }
      const detail=el('button','text-button','Xem chi tiết');detail.type='button';detail.addEventListener('click',()=>{
        const details=audit?[
          ['Thời gian',time(row.timestamp)],['Tác vụ',recordAction(row.action)],['Giai đoạn',row.phase==='start'?'Bắt đầu':'Kết thúc'],['Kết quả',badge(row.result,row.phase==='start'?'Đã bắt đầu':undefined)],['Mã thoát',row.exit_code],['Thời lượng',age(row.duration_seconds)],['Snapshot ID',el('span','path-text',text(row.snapshot_id,'Chưa có'))],['Kho',el('span','path-text',text(row.scope?.repository,'Chưa có định danh'))],['Máy chủ',text(row.scope?.hostname,'Chưa có định danh')],['Nguồn',paths(row.scope?.sources)],
        ]:[['Snapshot ID',el('span','path-text',row.id)],['Thời điểm',time(row.time)],['Máy chủ',row.hostname],['Thư mục nguồn',paths(row.paths)]];
        openDetails(audit?'Chi tiết nhật ký':'Chi tiết snapshot',details,audit?row.snapshot_id:row.id);
      });const actions=append(el('div','row-actions'),detail);if(!audit){const browse=el('a','text-button','Xem file');browse.href=`/snapshot-files?snapshot=${encodeURIComponent(row.id)}`;actions.prepend(browse);}cells.push(actions);cells.forEach((value,i)=>{const td=el('td');td.dataset.label=heads[i];td.append(value);tr.append(td);});body.append(tr);
    }
    table.append(body);section.node.append(append(el('div','table-wrap'),table));
  }
  const pagination=el('div','pagination-bar');const first=data.items.length?data.offset+1:0,last=data.items.length?data.offset+data.items.length:0;
  pagination.append(el('span','',`Hiển thị ${first}–${last} / ${data.available}`));
  const controls=el('div','pagination-controls');const prev=el('button','btn btn-outline-secondary','Trang trước'),next=el('button','btn btn-outline-secondary','Trang sau');
  prev.type=next.type='button';prev.disabled=data.offset===0;next.disabled=!data.has_more||data.offset+data.limit>10000;prev.dataset.disabled=String(prev.disabled);next.dataset.disabled=String(next.disabled);
  prev.addEventListener('click',()=>{offset=Math.max(0,data.offset-limit);load();});next.addEventListener('click',()=>{offset=data.offset+data.limit;load();});
  controls.append(prev,el('span','',`Trang ${Math.floor(data.offset/data.limit)+1}`),next);pagination.append(controls);section.node.append(pagination);
  return section.node;
}
async function load(){
  if(inFlight||ended||document.hidden)return;inFlight=true;clearTimeout(timer);controller=new AbortController();setBusy(true);
  const key=`${page}:${offset}:${limit}:${page==='snapshot-files'?location.search:''}`;
  try{
    setSession(await session(controller.signal));if(ended)return;
    let content,messages=[];
    if(page==='dashboard'){
      const [statusResult,scheduleResult]=await Promise.allSettled([report('/api/status','status',controller.signal),report('/api/schedule','schedule',controller.signal)]);
      for(const result of [statusResult,scheduleResult])if(result.status==='rejected'&&result.reason.status===401)throw result.reason;
      if(statusResult.status==='rejected')throw statusResult.reason;
      if(statusResult.value.partial)messages.push(notice('Báo cáo một phần','Một số thành phần chưa truy vấn được. Phần thông tin đọc được vẫn hiển thị; hãy xem các cảnh báo bên dưới.'));
      if(scheduleResult.status==='rejected')messages.push(notice('Chưa cập nhật được lịch sao lưu',`${errorText(scheduleResult.reason)} Thông tin lịch trong báo cáo trạng thái có thể không đầy đủ.`));
      content=overview(statusResult.value.data,scheduleResult.status==='fulfilled'?scheduleResult.value.data:null);
    }else if(page==='snapshot-files'){
      content=await filesView(controller.signal,offset,limit,newOffset=>{offset=newOffset;load();},endSession);
    }else if(page==='ai-analysis'){
      content=await aiView(controller.signal);
    }else if(page==='policy'){
      content=await policyView(controller.signal);
    }else if(page==='retention-preview'){
      content=await retentionView(controller.signal,offset,newOffset=>{offset=newOffset;load();});
    }else if(page==='jobs'){
      const result=await request(`/api/jobs?limit=${limit}&offset=${offset}`,{signal:controller.signal});
      updateJobDetails(result.payload.items);
      jobActive=result.payload.items.some(job=>['queued','running'].includes(job.state));
      document.querySelector('#auto-refresh-label').textContent=jobActive?'Tự cập nhật tác vụ mỗi 5 giây':'Tự làm mới mỗi 30 giây';
      content=jobsView(result.payload,newOffset=>{offset=newOffset;load();});
      if(!openedJob){const id=new URLSearchParams(location.search).get('job');let job=result.payload.items.find(job=>job.id===id);if(!job&&/^[a-f0-9-]{36}$/.test(id||''))job=(await request(`/api/jobs/${id}`,{signal:controller.signal})).payload;if(job){jobDetails(job);openedJob=true;}}
    }else if(page==='schedule'){
      const result=await report('/api/schedule','schedule',controller.signal);content=scheduleView(result.data);
      try{content.append(await scheduleControls(controller.signal));}catch(error){if(error.status===401)throw error;messages.push(notice('Chưa xác minh được phạm vi lịch',errorText(error),true));}
    }else{
      const operation=page==='audit'?'audit':'snapshots';const result=await report(`/api/${operation}?limit=${limit}&offset=${offset}`,operation,controller.signal);content=tableView(result.data,page==='audit');
    }
    if(page==='dashboard'){try{const cap=await getCapabilities(controller.signal);if(cap.enabled||cap.restore_enabled)content.prepend(workerNotice(cap));}catch(error){if(error.status===401)throw error;messages.push(notice('Chưa đọc được khả năng sao lưu',errorText(error),true));}}
    area.replaceChildren(content);activePageKey=key;previousContent=true;lastSuccess=new Date().toISOString();successfulStamp();showNotices(messages);failures=0;cache.set(key,true);
  }catch(error){
    if(error.name==='AbortError')return;
    if(error.status===401){endSession();return;}
    failures=Math.min(failures+1,4);
    const stale=previousContent&&activePageKey===key;
    if(!stale){area.replaceChildren(empty('Chưa tải được dữ liệu',`${errorText(error)} Sử dụng nút Làm mới để thử lại.`,'alert'));previousContent=false;lastSuccess=null;updated.replaceChildren(icon('clock'),document.createTextNode('Chưa lấy được dữ liệu'));}
    else successfulStamp(true);
    showNotices([notice(stale?'Dữ liệu cũ — làm mới chưa thành công':'Truy vấn chưa thành công',errorText(error),true)]);
  }finally{inFlight=false;if(!ended){setBusy(false);plan();}}
}

initializeJobs(()=>session(),endSession);
initializeManagement(endSession);
initializeAI(endSession);
if(page==='ai-analysis'){auto.checked=false;auto.disabled=true;document.querySelector('#auto-refresh-label').textContent='Trang AI chỉ làm mới theo yêu cầu';}
document.querySelector('#backup-button').addEventListener('click',confirmBackup);
refreshButton.addEventListener('click',()=>{if(!inFlight)load();});
auto.addEventListener('change',()=>{clearTimeout(timer);if(auto.checked)plan();toast(auto.checked?'Đã bật tự làm mới khi trang đang hiển thị.':'Đã tạm dừng tự làm mới.');});
document.addEventListener('visibilitychange',()=>{if(document.hidden){clearTimeout(timer);controller?.abort();}else if(!ended)load();});
const sidebar=document.querySelector('#sidebar'),sidebarToggle=document.querySelector('#sidebar-toggle'),backdrop=document.querySelector('#sidebar-backdrop');
const smallWindow=window.matchMedia('(max-width: 767px)');
function closeSidebar(){sidebar.classList.remove('open');backdrop.hidden=true;sidebarToggle.setAttribute('aria-expanded','false');sidebar.inert=smallWindow.matches;}
closeSidebar();smallWindow.addEventListener('change',closeSidebar);
sidebarToggle.addEventListener('click',()=>{const open=!sidebar.classList.contains('open');sidebar.classList.toggle('open',open);sidebar.inert=!open&&smallWindow.matches;backdrop.hidden=!open;sidebarToggle.setAttribute('aria-expanded',String(open));if(open)sidebar.querySelector('a').focus();});
backdrop.addEventListener('click',()=>{closeSidebar();sidebarToggle.focus();});
const accountToggle=document.querySelector('#account-toggle'), accountMenu=document.querySelector('#account-menu');
accountToggle.addEventListener('click',()=>{accountMenu.hidden=!accountMenu.hidden;accountToggle.setAttribute('aria-expanded',String(!accountMenu.hidden));if(!accountMenu.hidden)document.querySelector('#logout-button').focus();});
document.addEventListener('click',event=>{if(!event.target.closest('.account-wrap')){accountMenu.hidden=true;accountToggle.setAttribute('aria-expanded','false');}});
document.addEventListener('keydown',event=>{
  if(event.key==='Escape'){if(!accountMenu.hidden){accountMenu.hidden=true;accountToggle.setAttribute('aria-expanded','false');accountToggle.focus();}if(sidebar.classList.contains('open')){closeSidebar();sidebarToggle.focus();}}
  if(event.key==='Tab'&&sidebar.classList.contains('open')){const focusable=[...sidebar.querySelectorAll('a'),sidebarToggle];const index=focusable.indexOf(document.activeElement);if(event.shiftKey&&index===0){event.preventDefault();focusable.at(-1).focus();}else if(!event.shiftKey&&index===focusable.length-1){event.preventDefault();focusable[0].focus();}}
});
document.querySelector('#close-detail').addEventListener('click',()=>document.querySelector('#detail-dialog').close());
document.querySelector('#detail-dialog').addEventListener('click',event=>{if(event.target===event.currentTarget){const bounds=event.currentTarget.getBoundingClientRect();if(event.clientX<bounds.left||event.clientX>bounds.right||event.clientY<bounds.top||event.clientY>bounds.bottom)event.currentTarget.close();}});
document.querySelector('#logout-button').addEventListener('click',async event=>{
  const button=event.currentTarget;if(button.disabled)return;button.disabled=true;clearTimeout(timer);controller?.abort();
  try{const identity=await session();csrfToken=identity.csrf_token;await request('/api/auth/logout',{method:'POST',headers:{'X-CSRF-Token':csrfToken}});endSession();}
  catch(error){if(error.status===401){endSession();return;}toast(errorText(error));button.disabled=false;plan();}
});
window.addEventListener('pagehide',()=>{clearJobs();clearTimeout(timer);clearTimeout(expiryTimer);controller?.abort();cache.clear();area.replaceChildren();noticeHost.replaceChildren();document.querySelector('#detail-body').replaceChildren();document.querySelector('#detail-dialog').close();document.querySelector('#account-name').textContent='Tài khoản';csrfToken='';});
window.addEventListener('pageshow',event=>{if(event.persisted){previousContent=false;lastSuccess=null;load();}});
load();
