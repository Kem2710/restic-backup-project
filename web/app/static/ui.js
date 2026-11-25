/* Mọi chuỗi lấy từ API được chèn dưới dạng text, không qua innerHTML. */
export function el(tag, className = '', text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}
export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.classList.add('icon'); svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS(svg.namespaceURI, 'use');
  use.setAttribute('href', `/static/icons.svg#${name}`); svg.append(use); return svg;
}
export function append(parent, ...children) { parent.append(...children.filter(Boolean)); return parent; }
export function text(value, fallback = 'Không xác định') { return value === null || value === undefined || value === '' ? fallback : String(value); }
export function time(value) {
  if (value === null || value === undefined || value === '' || value === 0 || value === '0' || value === 'n/a' || value === '(null)') return 'Chưa có';
  const date = new Date(typeof value === 'number' ? value * 1000 : value);
  return Number.isNaN(date.getTime()) ? String(value) : new Intl.DateTimeFormat('vi-VN', {dateStyle:'short', timeStyle:'medium'}).format(date);
}
export function age(seconds) {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds < 0) return 'Không xác định';
  if (seconds < 60) return `${Math.floor(seconds)} giây`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} phút`;
  return `${Math.floor(seconds / 3600)} giờ ${Math.floor(seconds % 3600 / 60)} phút`;
}
const states = {
  queued:['Chờ xử lý','neutral'], interrupted:['Gián đoạn','warn'],
  fresh:['Còn mới','good'], overdue:['Đã quá hạn','warn'], unknown:['Chưa xác minh','neutral'],
  'never-backed-up':['Chưa có bản sao','neutral'], success:['Thành công','good'], succeeded:['Đã hoàn tất','good'],
  incomplete:['Không đầy đủ','warn'], failed:['Thất bại','bad'], running:['Đang chạy','info'],
  waiting:['Đang chờ lịch','good'], inactive:['Chưa hoạt động','neutral'], dead:['Đã dừng','neutral'],
  active:['Đang hoạt động','good'], enabled:['Đã bật','good'], disabled:['Đã tắt','neutral'],
  static:['Không bật độc lập','neutral'], not_installed:['Chưa cài đặt','neutral'],
  not_run_in_current_manager:['Chưa có thông tin lần chạy','neutral'], query_failed:['Không truy vấn được','bad'],
  not_available:['Không có công cụ systemd','neutral'], unreachable:['Không kết nối được','bad'], reachable:['Truy cập được','good'],
  loaded:['Đã cài đặt','good'], 'not-found':['Chưa cài đặt','neutral'], accessible:['Truy cập được','good'],
  not_initialized:['Chưa khởi tạo','neutral'], mount_unavailable:['Ổ chưa sẵn sàng','warn'],
  password_unavailable:['Chưa mở được kho','warn'], dependency_missing:['Thiếu công cụ','warn'],
  load_error:['Lỗi nạp tác vụ','bad'], activating:['Đang khởi chạy','info'], deactivating:['Đang kết thúc','info'],
};
export function stateLabel(value) { return states[value]?.[0] || 'Không xác định'; }
export function badge(value, override) {
  const [label,tone] = states[value] || ['Không xác định','neutral'];
  const node = el('span', `status-badge tone-${tone}`);
  node.append(icon(tone === 'good' ? 'check' : tone === 'warn' || tone === 'bad' ? 'alert' : 'info'), document.createTextNode(override || label));
  return node;
}
export function note(message) { return append(el('div','helper-note'),icon('info'),el('span','',message)); }
export function empty(title, message, glyph='box') { return append(el('div','empty-state'),icon(glyph),el('h2','',title),el('p','',message)); }
export function panel(title, description, glyph) {
  const node=el('section','panel'), header=el('div','panel-header'), heading=el('div');
  heading.append(append(el('h2'), icon(glyph || 'info'),document.createTextNode(title)));
  if(description) heading.append(el('p','',description));
  header.append(heading); node.append(header); const body=el('div','panel-content'); node.append(body);
  return {node,header,body};
}
export function records(values) {
  const dl=el('dl','record-list');
  for (const [label,value] of values) dl.append(append(el('div'),el('dt','',label),append(el('dd'),value instanceof Node ? value : document.createTextNode(text(value)))));
  return dl;
}
let toastTimer;
export function toast(message) {
  const host=document.querySelector('#feedback-toast'); const body=document.querySelector('#toast-text');
  if (!host || !body) return;
  body.replaceChildren(icon('info'),document.createTextNode(message));
  if (window.bootstrap?.Toast) window.bootstrap.Toast.getOrCreateInstance(host,{delay:2800}).show();
  else {host.classList.add('show'); clearTimeout(toastTimer); toastTimer=setTimeout(()=>host.classList.remove('show'),2800);}
}
export function copyButton(value, label='Sao chép ID', successMessage='Đã sao chép ID đầy đủ.') {
  const button=el('button','icon-button'); button.type='button'; button.setAttribute('aria-label',label);button.title=label;button.append(icon('copy'));
  button.addEventListener('click',async()=>{
    try {await navigator.clipboard.writeText(value);toast(successMessage);}
    catch {toast(label.includes('đường dẫn')?'Chưa sao chép được. Chọn đường dẫn trong chi tiết để sao chép.':'Chưa sao chép được. Mở chi tiết để chọn và sao chép ID.');}
  });return button;
}
export function paths(values) {
  const node=el('div','path-list');
  if (!Array.isArray(values) || !values.length) node.append(el('span','text-muted-custom','Chưa có'));
  else values.forEach(path=>node.append(el('span','path-text',path)));
  return node;
}
export function openDetails(title, values, id) {
  const dialog=document.querySelector('#detail-dialog');
  document.querySelector('#detail-title').textContent=title;
  const body=document.querySelector('#detail-body'); body.replaceChildren(records(values));
  if(id){const copy=copyButton(id,'Sao chép ID đầy đủ');copy.className='btn btn-outline-secondary copy-detail';copy.append(document.createTextNode(' Sao chép ID'));body.append(copy);}
  if(!dialog.open){dialog.showModal(); document.querySelector('#close-detail').focus();}
}
export function notice(title, message, error=false) {
  return append(el('div',`notice${error?' notice-error':''}`),icon(error?'alert':'info'),append(el('div'),el('strong','',title),el('span','',message)));
}
