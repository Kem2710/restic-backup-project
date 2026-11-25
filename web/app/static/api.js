export class ApiError extends Error {
  constructor(status, message) { super(message); this.status=status; }
}
export function errorMessage(status) {
  return ({422:'Thông tin gửi chưa hợp lệ. Kiểm tra các trường và giới hạn được hướng dẫn.',403:'Không có quyền truy cập hoặc phiên bảo vệ không hợp lệ. Hãy đăng nhập lại nếu cần.',429:'Bạn đã gửi quá nhiều yêu cầu. Vui lòng chờ rồi thử lại.',502:'Không đọc được dữ liệu từ hệ thống sao lưu.',503:'Hệ thống đang bận hoặc chưa sẵn sàng. Vui lòng thử lại sau.',504:'Truy vấn mất quá nhiều thời gian. Hãy thử lại sau.'})[status] || 'Không tải được dữ liệu. Kiểm tra kết nối và thử lại.';
}
export async function request(url, options={}) {
  let response;
  try {response=await fetch(url,{...options,credentials:'same-origin',cache:'no-store'});}
  catch(error){if(error.name==='AbortError')throw error;throw new ApiError(0,'Mất kết nối với máy chủ. Kiểm tra máy chủ rồi thử làm mới.');}
  if(response.status===401)throw new ApiError(401,'Phiên đăng nhập đã kết thúc.');
  let payload;
  try{payload=await response.json();}catch{throw new ApiError(response.status,'Phản hồi của máy chủ không đúng định dạng. Vui lòng thử lại.');}
  if(!response.ok){const error=new ApiError(response.status,(url.startsWith('/api/ai')||url.startsWith('/api/jobs')||url.startsWith('/api/policy')||url.startsWith('/api/schedule/')||url.includes('/files'))&&typeof payload.detail?.message==='string'?payload.detail.message:errorMessage(response.status));error.payload=payload;throw error;}
  return {response,payload};
}
const object=value=>value!==null && typeof value==='object' && !Array.isArray(value);
export async function report(url, operation, signal) {
  const {response,payload}=await request(url,{signal});
  if(!object(payload)||!['ok','partial'].includes(payload.outcome)||!object(payload.cli)||payload.cli.operation!==operation||!Number.isInteger(payload.cli.exit_code)||!object(payload.data))throw new ApiError(502,'Dữ liệu trả về chưa đúng hợp đồng. Không sử dụng dữ liệu này.');
  if(response.status===207 && (operation!=='status'||payload.outcome!=='partial'||payload.cli.exit_code!==70))throw new ApiError(502,'Báo cáo một phần không hợp lệ.');
  if(response.status===200 && (payload.outcome!=='ok'||payload.cli.exit_code!==0))throw new ApiError(502,'Kết quả truy vấn không nhất quán.');
  const data=payload.data;
  if(operation==='status'&&(!object(data.freshness)||!object(data.scope)||!object(data.repository)||!Array.isArray(data.sources)||!Array.isArray(data.warnings)||!object(data.systemd)))throw new ApiError(502,'Báo cáo trạng thái thiếu thông tin cần thiết.');
  if(['snapshots','audit'].includes(operation)&&(!Array.isArray(data.items)||!Number.isInteger(data.available)||!Number.isInteger(data.limit)||!Number.isInteger(data.offset)||typeof data.has_more!=='boolean'||typeof data.scope!=='string'))throw new ApiError(502,'Danh sách trả về không hợp lệ.');
  if(operation==='schedule'&&typeof data.manager!=='string')throw new ApiError(502,'Thông tin lịch sao lưu không hợp lệ.');
  return {data,partial:response.status===207};
}
export async function session(signal) {
  const {payload}=await request('/api/auth/session',{signal});
  if(typeof payload.username!=='string'||!Number.isFinite(payload.expires_at)||typeof payload.csrf_token!=='string')throw new ApiError(502,'Không đọc được phiên đăng nhập.');
  return payload;
}
