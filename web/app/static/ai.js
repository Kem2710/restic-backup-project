/* Nội dung AI và bằng chứng chỉ được render thành text, không dùng HTML từ model. */
import {request,session} from './api.js';
import {el,append,icon,panel,note,notice,records,badge,time,copyButton} from './ui.js';

const operations={backup:'Sao lưu',restore:'Khôi phục',check:'Kiểm tra cấu trúc kho',check_read_data:'Đọc toàn bộ dữ liệu',retention_preview:'Xem trước retention',policy_update:'Đổi chính sách',schedule_install:'Cài lịch',schedule_update:'Đổi lịch',schedule_enable:'Bật lịch',schedule_disable:'Tắt lịch'};
const sources={job:'Tác vụ gốc',summary:'Tóm tắt CLI',diagnostics:'Bộ đếm chẩn đoán',structured_diagnostic:'Chẩn đoán có cấu trúc',correlated_audit:'Audit đã đối chiếu tương quan'};
const components={contents:'bằng chứng',model:'model',system_instruction:'chỉ dẫn hệ thống',response_json_schema:'schema đầu ra',response_schema:'schema đầu ra',response_mime_type:'định dạng đầu ra',max_output_tokens:'giới hạn token',tools:'cấu hình công cụ',automatic_function_calling:'gọi hàm tự động',automatic_continuation:'tự nối tiếp yêu cầu',prompt_version:'phiên bản prompt'};
const fields={operation:'Loại tác vụ',state:'Trạng thái gốc',cli_exit_code:'Mã thoát CLI',created_at:'Tạo lúc',started_at:'Bắt đầu',finished_at:'Kết thúc',reported_error_code:'Mã chẩn đoán do hệ thống ghi nhận',mode:'Chế độ',signal:'Tín hiệu đã quan sát',stderr_bytes:'Số byte stderr',stdout_bytes:'Số byte stdout',raw_output_stored:'Có lưu đầu ra thô',summary_found:'Có tóm tắt CLI',output_truncated:'Đầu ra vượt ngưỡng',result_truncated:'Kết quả vượt ngưỡng',recovered_from_correlated_audit:'Phục hồi kết quả từ audit',end_exit_code:'Mã thoát trong audit',end_result:'Kết quả trong audit',total_files_processed:'Số file đã xử lý',total_bytes_processed:'Số byte đã xử lý',data_added:'Số byte thêm vào kho',total_files:'Số file trong phạm vi',files_restored:'Số mục khôi phục',total_bytes:'Số byte trong phạm vi',bytes_restored:'Số byte khôi phục',files_skipped:'Số file bỏ qua',bytes_skipped:'Số byte bỏ qua'};
const checks={review_job:'Đọc lại chi tiết tác vụ gốc và thời điểm.',compare_audit:'Đối chiếu audit có đúng mã tương quan tại máy chủ.',inspect_source_access:'Kiểm tra sự tồn tại và quyền đọc nguồn bằng tài khoản chạy tác vụ; chưa sửa quyền.',inspect_storage:'Kiểm tra khả năng truy cập và dung lượng ổ đĩa tại máy chủ.',inspect_repository_activity:'Kiểm tra tác vụ khác đang sử dụng kho; chưa thay đổi khóa.',review_repository_credentials:'Kiểm tra cấu hình và file mật khẩu tại máy chủ; không đưa mật khẩu vào AI.',collect_more_evidence:'Thu thập thêm bằng chứng chẩn đoán có cấu trúc trước khi kết luận.'};
let expired=()=>{}, sending=false;
export function initializeAI(onExpired){expired=onExpired;}
function link(label,url,className='btn btn-outline-secondary'){const a=el('a',className,label);a.href=url;return a;}
function safeId(value){return /^[a-f0-9-]{36}$/.test(value||'');}
function valueText(fact){if(fact.code.endsWith('_at'))return time(fact.value);if(typeof fact.value==='boolean')return fact.value?'Có':'Không';return ({...operations,metadata:'Kiểm tra cấu trúc',read_data:'Đọc toàn bộ dữ liệu',all:'Toàn bộ',selected:'Mục được chọn',failed:'Thất bại',incomplete:'Không đầy đủ',interrupted:'Gián đoạn',succeeded:'Đã hoàn tất',success:'Thành công',source_permission_denied:'Restic ghi nhận truy cập nguồn bị từ chối',source_entry_missing:'Restic ghi nhận mục nguồn không tồn tại'})[fact.value]??String(fact.value);}
function payloadDisclosure(payload){const details=el('details','ai-disclosure');details.append(el('summary','','Xem dữ liệu gửi'),el('p','text-muted-custom','Đây là dữ liệu và cấu hình yêu cầu gửi qua SDK, gồm chỉ dẫn và schema cố định. Key xác thực không có trong đối tượng này. Không gửi tên người dùng, đường dẫn, nội dung file, phiên hoặc log thô.'));const pre=el('pre','ai-payload');pre.append(el('code','',JSON.stringify(payload,null,2)));details.append(pre);return details;}
function citations(ids){const row=el('div','ai-citations');for(const id of ids)row.append(link(id,`#evidence-${id}`,'ai-evidence-link'));return row;}
export function assistantCard(job){
  const box=el('section','ai-assistant');box.append(append(el('h3'),icon('shield'),el('span','','Trợ lý phân tích sự cố')));
  if(['queued','running'].includes(job.state)){box.append(el('p','','Tác vụ chưa kết thúc. Chờ trạng thái cuối để có bằng chứng ổn định trước khi phân tích.'));return box;}
  box.append(el('p','',job.state==='succeeded'?'AI có thể tóm tắt và đối chiếu bằng chứng của tác vụ thành công.':'Xem xét bằng chứng của tác vụ; AI chỉ hỗ trợ nhận định, không vận hành hệ thống.'));
  const status=el('div','ai-assistant-status','Đang đọc khả năng phân tích…');status.setAttribute('aria-live','polite');box.append(status);
  request(`/api/jobs/${encodeURIComponent(job.id)}/ai`).then(({payload:data})=>{
    if(!box.isConnected)return;status.replaceChildren();
    if(data.latest)status.append(link('Xem phân tích đã lưu',`/ai-analysis?job=${job.id}&analysis=${data.latest.id}`));
    else if(data.enabled)status.append(link('Phân tích bằng AI',`/ai-analysis?job=${job.id}`,'btn btn-ai'));
    if(data.availability!=='ready')status.append(el('p','',data.message));
    if(!data.sufficient_evidence)status.append(el('p','text-muted-custom','Chưa đủ dữ liệu để xác định nguyên nhân. Tác vụ cũ không có log thô để đọc lại.'));
  }).catch(error=>{if(!box.isConnected)return;if(error.status===401)expired();else status.textContent=error.message;});return box;
}
function evidencePanel(payload){
  const section=panel('Bằng chứng hệ thống','Dữ liệu do server lọc, tách biệt với nhận định AI. Mã E được dùng để đối chiếu từng phát biểu.','list');const list=el('div','ai-evidence-list');
  for(const fact of payload.evidence){const item=el('article','ai-evidence');item.id=`evidence-${fact.id}`;item.tabIndex=-1;item.append(append(el('div','ai-evidence-meta'),el('span','ai-evidence-code',fact.id),el('small','',sources[fact.source]||fact.source)),el('strong','',fields[fact.code]||fact.code),el('p','',valueText(fact)));list.append(item);}section.body.append(list);return section.node;
}
function resultView(data,preview){
  const fragment=document.createDocumentFragment(),result=data.result;
  const hero=panel('Phân tích đã lưu','AI hỗ trợ — cần đối chiếu bằng chứng. Kết quả không thay đổi trạng thái tác vụ gốc.','shield');
  hero.body.append(records([['Dịch vụ/model',`${data.provider_label} · ${data.model}`],['Thời điểm phân tích',time(data.finished_at)],['Tác vụ gốc',badge(preview.state)],['Trạng thái phân tích',badge(data.state)]]));
  if(data.provider!=='gemini')hero.body.prepend(notice('Kết quả dùng provider giả','Dữ liệu kiểm thử giao diện; không phải kết quả gọi Gemini thật.'));
  if(preview.evidence_changed){const changes=(data.changed_components||preview.changed_components||[]).map(name=>components[name]).filter(Boolean);hero.body.append(notice('Bằng chứng hoặc cấu hình yêu cầu đã thay đổi',`Phân tích này giữ nguyên kết quả và lỗi của lần gọi cũ.${changes.length?' Thành phần thay đổi: '+changes.join(', ')+'.':''} Cần xem trước lại trước khi gửi mới. Cảnh báo này không xác định nguyên nhân lỗi dịch vụ.`,true),link('Xem trước bằng chứng hiện tại',`/ai-analysis?job=${data.job_id}&new=1`));}
  if(data.state==='running'){hero.body.append(note('Server đã nhận lượt phân tích và đang chờ dịch vụ. Không gửi lại; dùng Làm mới để xem kết quả đã lưu.'));fragment.append(hero.node);return fragment;}
  if(data.state!=='succeeded'||!result){hero.body.append(notice('Phân tích chưa thành công',data.message||'Cần đối chiếu lần gọi này; không tự thử lại.',true),link('Xem trước và xác nhận gửi lại',`/ai-analysis?job=${data.job_id}&retry_of=${data.id}`));fragment.append(hero.node,evidencePanel(data.payload));return fragment;}
  fragment.append(hero.node);
  const summary=panel('Tóm tắt','Nhận định do AI tạo; cần đối chiếu với dữ liệu hệ thống bên dưới.','info');summary.body.append(el('p','ai-summary',result.summary));const copy=copyButton(result.summary,'Sao chép bản tóm tắt','Đã sao chép bản tóm tắt.');copy.className='btn btn-outline-secondary';copy.append(document.createTextNode(' Sao chép tóm tắt'));summary.body.append(copy);fragment.append(summary.node);
  if(result.insufficient_evidence)fragment.append(notice(preview.state==='succeeded'?'Chưa đủ dữ liệu để đánh giá đầy đủ':'Chưa đủ dữ liệu để xác định nguyên nhân','Không suy ra nguyên nhân từ riêng mã thoát hoặc số byte stderr. Thu thập thêm bằng chứng tại máy chủ.'));
  fragment.append(evidencePanel(data.payload));
  const columns=el('div','ai-result-columns'),observed=panel('Diễn giải của AI','Các phát biểu này là diễn giải, không thay thế bằng chứng hệ thống.','info'),causes=panel('Nguyên nhân có thể','Giả thuyết cần kiểm tra; không phải sự kiện đã xác minh.','alert');
  for(const item of result.observations)observed.body.append(append(el('article','ai-claim'),el('p','',item.text),citations(item.evidence_ids)));
  for(const item of result.possible_causes)causes.body.append(append(el('article','ai-claim'),el('p','',item.text),citations(item.evidence_ids)));
  if(!result.possible_causes.length)causes.body.append(note(preview.state==='succeeded'?'Đánh giá bằng chứng của tác vụ thành công; không tạo sự cố.':'Chưa có đủ cơ sở để nêu nguyên nhân cụ thể.'));
  columns.append(observed.node,causes.node);fragment.append(columns);
  const steps=panel('Các bước kiểm tra đề xuất','Chỉ là hướng dẫn cho quản trị viên; không có thao tác thực thi qua AI.','list'),list=el('ol','ai-check-list');
  for(const item of result.suggested_checks)list.append(append(el('li'),el('h3','',checks[item.check]),el('p','',item.purpose),el('p','',`Cần quan sát: ${item.expected}`),citations(item.evidence_ids)));steps.body.append(list);fragment.append(steps.node);
  const limits=panel('Giới hạn phân tích','Structured output chỉ kiểm tra cấu trúc; không bảo đảm nội dung nhận định đúng.','shield'),ul=el('ul');for(const line of result.limitations)ul.append(el('li','',line));limits.body.append(ul);fragment.append(limits.node);
  const tech=el('details','ai-disclosure');tech.append(el('summary','','Thông tin kỹ thuật'),records([['Fingerprint',el('span','path-text',data.fingerprint)],['Provider',data.provider],['Model',data.model],['Phiên bản prompt',data.prompt_version],['Mã phân tích',el('span','path-text',data.id)]]),payloadDisclosure(data.request||data.payload));fragment.append(tech);return fragment;
}
export async function aiView(signal){
  const query=new URLSearchParams(location.search),job=query.get('job'),analysis=query.get('analysis'),retry=query.get('retry_of')||'';
  if(!safeId(job)||analysis&&!safeId(analysis)||retry&&!safeId(retry))throw new Error('Chọn đúng tác vụ từ trang Tác vụ.');
  const {payload:preview}=await request(`/api/jobs/${job}/ai?retry_of=${encodeURIComponent(retry)}`,{signal});
  const fragment=document.createDocumentFragment();fragment.append(append(el('div','ai-page-toolbar'),link('← Quay lại đúng tác vụ',`/jobs?job=${job}`),el('span','ai-support-label','AI hỗ trợ — cần đối chiếu bằng chứng')));
  if(analysis||preview.latest&&!retry&&query.get('new')!=='1'){
    let data=preview.latest;if(analysis)data=(await request(`/api/ai/analyses/${analysis}`,{signal})).payload;
    if(Object.hasOwn(data,'evidence_changed'))preview.evidence_changed=data.evidence_changed;
    if(data.evidence_comparison==='unavailable')fragment.append(notice('Chưa đối chiếu được bằng chứng hiện tại','Đang hiển thị dữ liệu được lưu cùng lần phân tích.'));
    if(data.job_id!==job)throw new Error('Phân tích không thuộc tác vụ đang chọn.');
    fragment.append(resultView(data,preview));return fragment;
  }
  const section=panel('Xác nhận gửi phân tích','Chỉ gửi dữ liệu đã lọc sau khi bạn xác nhận. Không tự phân tích khi mở trang.','shield');
  section.body.append(records([['Tác vụ',`${operations[preview.operation]||'Tác vụ'} · ${job.slice(0,8)}`],['Trạng thái gốc',badge(preview.state)],['Thời điểm',time(preview.created_at)],['Dịch vụ dự kiến',preview.provider_label],['Model',preview.model||'Chưa cấu hình']]));
  section.body.append(notice('Dữ liệu được gửi đến dịch vụ AI bên ngoài','Gemini nhận dữ liệu chẩn đoán đã lọc. Không gửi nội dung file, đường dẫn nguồn/kho, tên người dùng, mật khẩu, API key, session hoặc toàn bộ nhật ký.'));
  if(preview.provider_label!=='Gemini')section.body.append(note('Luồng kiểm thử với provider giả; không gọi Gemini thật.'));
  if(!preview.sufficient_evidence)section.body.append(notice(preview.state==='succeeded'?'Chưa đủ dữ liệu để đánh giá đầy đủ':'Chưa đủ dữ liệu để xác định nguyên nhân','AI chỉ có thể tóm tắt sự kiện hiện có và nêu dữ liệu còn thiếu. Không có log thô để khôi phục.'));
  if(retry)section.body.append(notice('Đây là một lần gửi mới','Lần trước có thể đã được dịch vụ tính phí. Chỉ tiếp tục nếu bạn chủ động muốn gửi lại.'));
  if(preview.availability!=='ready')section.body.append(notice('Chưa sẵn sàng gửi AI',preview.message,true));
  if(!preview.eligible)section.body.append(note('Tác vụ đang chờ hoặc đang chạy; chưa thể phân tích.'));
  const dataDetails=payloadDisclosure(preview.request||preview.payload);section.body.append(dataDetails);
  const feedback=el('div');feedback.setAttribute('aria-live','polite');const button=append(el('button','btn btn-ai'),icon('shield'),el('span','','Gửi phân tích'));button.type='button';button.disabled=sending||preview.availability!=='ready'||!preview.eligible;
  const key=crypto.randomUUID();
  button.addEventListener('click',async()=>{
    if(sending)return;sending=true;button.disabled=true;button.lastChild.textContent='Đang chờ dịch vụ…';const spinner=el('span','spinner-border spinner-border-sm');spinner.setAttribute('aria-hidden','true');feedback.replaceChildren(append(el('div','ai-processing'),spinner,el('span','','Server đang xử lý yêu cầu. Giữ trang mở để nhận kết quả; không gửi lại khi mất kết nối.')));
    try{const auth=await session();const {payload:result}=await request(`/api/jobs/${job}/ai`,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':auth.csrf_token,'Idempotency-Key':key},body:JSON.stringify({confirmation_fingerprint:preview.fingerprint,retry_of:retry})});location.assign(`/ai-analysis?job=${job}&analysis=${result.id}`);}
    catch(error){if(error.status===401)expired();else feedback.replaceChildren(notice('Chưa xác nhận được kết quả',error.message+' Kiểm tra phân tích đã lưu trước khi tạo lần gửi mới.',true));button.lastChild.textContent='Kiểm tra lại cùng yêu cầu';button.disabled=false;}
    finally{sending=false;}
  });
  section.body.append(feedback,append(el('div','page-actions'),link('Quay lại',`/jobs?job=${job}`),button));fragment.append(section.node);return fragment;
}
