import {request, ApiError} from '/static/api.js';
const form=document.querySelector('#login-form');
const notice=document.querySelector('#login-notice');
const submit=document.querySelector('#login-submit');
const password=document.querySelector('#password');
function resetPassword(){password.value='';password.type='password';const toggle=document.querySelector('#toggle-password');toggle.setAttribute('aria-pressed','false');toggle.setAttribute('aria-label','Hiện mật khẩu');}
function message(value){notice.textContent=value;notice.hidden=false;}
if(new URLSearchParams(location.search).get('expired')==='1')message('Phiên đã kết thúc. Vui lòng đăng nhập lại để xem dữ liệu.');
document.querySelector('#toggle-password').addEventListener('click',event=>{
  const button=event.currentTarget;const visible=password.type==='password';password.type=visible?'text':'password';button.setAttribute('aria-pressed',String(visible));button.setAttribute('aria-label',visible?'Ẩn mật khẩu':'Hiện mật khẩu');
});
let submitting=false;
form.addEventListener('submit',async event=>{
  event.preventDefault();if(submitting)return;submitting=true;notice.hidden=true;submit.disabled=true;submit.querySelector('.spinner-border').hidden=false;
  try{
    const {payload}=await request('/api/auth/csrf');
    if(typeof payload.csrf_token!=='string')throw new Error('Không khởi tạo được phiên bảo vệ.');
    const response=await fetch('/api/auth/login',{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRF-Token':payload.csrf_token},body:JSON.stringify({username:form.username.value,password:password.value})});
    resetPassword();
    if(response.status===401)throw new Error('Tên đăng nhập hoặc mật khẩu chưa đúng. Vui lòng thử lại.');
    if(response.status===429)throw new Error('Đã đạt giới hạn thử đăng nhập. Vui lòng chờ vài phút rồi thử lại.');
    if(response.status===403)throw new Error('Phiên bảo vệ không hợp lệ. Làm mới trang và kiểm tra địa chỉ truy cập.');
    if(!response.ok)throw new Error('Chưa đăng nhập được. Kiểm tra kết nối rồi thử lại.');
    const data=await response.json();if(!data.username||!data.csrf_token)throw new Error('Phản hồi đăng nhập không hợp lệ.');
    location.replace('/dashboard');
  }catch(error){resetPassword();message(error instanceof TypeError?'Không kết nối được với máy chủ. Vui lòng thử lại.':error instanceof ApiError?error.message:(error.message||'Không kết nối được với máy chủ.'));}
  finally{submitting=false;submit.disabled=false;submit.querySelector('.spinner-border').hidden=true;}
});
window.addEventListener('pagehide',resetPassword);
