# Pure evidence aggregation. The wall clock is supplied by the Bash caller.
def warn($code; $message; $action): {code:$code,message:$message,action:$action};
def newest: sort_by(._status_epoch // -1) | last | if .==null then . else del(._status_epoch) end;
$snapshots[0] as $snapshots | $events[0] as $events |
($snapshots | map(select(.hostname==$scope.hostname and (.paths|sort|unique)==$scope.sources))) as $matching |
($events | sort_by(.epoch // -1) | last) as $last |
([$events[] | select(.result=="success" and .exit_code==0 and (.snapshot_id|type)=="string") |
  . as $e | select(any($matching[]; .id==$e.snapshot_id))] | sort_by(.epoch // -1) | last) as $full |
($matching | newest) as $latest_matching |
($full != null and ($full.epoch==null or $full.epoch>$now)) as $bad_full_time |
(any($events[]; .epoch==null or .epoch>$now)) as $bad_event_time |
(if $bad_full_time or $bad_event_time or $snapshot_time_bad then "unknown"
 elif $full!=null then (if ($now-$full.epoch)>($max_hours*3600) then "overdue" else "fresh" end)
 elif (($state=="accessible" and ($matching|length)==0) or $state=="not_initialized") and ($events|length)==0 then "never-backed-up"
 else "unknown" end) as $freshness |
{
 schema_version:1, queried_at_epoch:$now, query_exit_code:$query_rc, scope:$scope, sources:$sources,
 repository:{state:$state,accessible:($state=="accessible"),exit_code:$repo_rc},
 latest_snapshot:($snapshots|newest), latest_matching_snapshot:$latest_matching,
 last_backup:$last, last_full_backup:$full,
 freshness:{state:$freshness,age_seconds:(if $full!=null and ($bad_full_time|not) then $now-$full.epoch else null end),max_backup_age_hours:$max_hours},
 audit:{legacy_backup_events:$legacy,malformed_records:$malformed,matching_events:($events|length),evidence:"scoped audit + retained matching snapshot; no inference from snapshot existence alone"},
 systemd:$scheduler,
 warnings:[
   (if $state!="accessible" then warn("repository_unavailable"; "Không truy cập được kho hoặc kho chưa init."; "Kiểm tra dependency, mật khẩu, đường dẫn và mount; chỉ init chủ động nếu tạo kho mới.") else empty end),
   (if any($sources[]; .readable==false) then warn("source_unavailable"; "Có nguồn bị xóa hoặc không đọc được; status và restore vẫn dùng được."; "Khôi phục vào đích mới hoặc sửa quyền trước lần backup sau.") else empty end),
   (if $last.result=="incomplete" or $last.exit_code==3 then warn("last_backup_incomplete"; "Backup gần nhất không đầy đủ (exit 3); snapshot tồn tại không chứng minh đủ dữ liệu."; "Sửa file không đọc được và chạy lại backup.") elif $last!=null and $last.result!="success" then warn("last_backup_failed"; "Backup gần nhất thất bại."; "Xem logs và stderr; khắc phục trước lần chạy tiếp.") else empty end),
   (if $freshness=="overdue" then warn("backup_overdue"; "Bản sao đầy đủ có bằng chứng đã quá ngưỡng."; "Kiểm tra timer và chạy backup chủ động khi phù hợp.") elif $freshness=="never-backed-up" then warn("never_backed_up"; "Chưa có snapshot đúng host/bộ nguồn hiện tại trong kho truy cập được, hoặc kho chưa init."; "Kiểm tra cấu hình, init chủ động nếu cần, rồi backup.") elif $freshness=="unknown" then warn("backup_unverified"; "Không đủ bằng chứng để đánh giá độ mới; không mặc định là fresh."; "Xem audit, snapshot và thực hiện backup đầy đủ cùng diễn tập restore.") else empty end),
   (if $bad_event_time then warn("audit_timestamp_anomaly"; "Audit có timestamp sai định dạng hoặc nằm trong tương lai."; "Kiểm tra đồng hồ và bản ghi; không sửa log thật để demo.") else empty end),
   (if $snapshot_time_bad then warn("snapshot_timestamp_anomaly"; "Snapshot đúng phạm vi có timestamp sai hoặc nằm trong tương lai."; "Kiểm tra đồng hồ của máy tạo snapshot; không suy ra fresh từ thời gian bất thường.") else empty end),
   (if $legacy>0 then warn("legacy_audit_unscoped"; "Log cũ không định danh kho/cấu hình nên không dùng để chứng minh thành công."; "Giữ log để tham khảo; backup mới sẽ ghi audit có phạm vi.") else empty end),
   (if $malformed>0 then warn("audit_malformed"; "Có dòng audit không phải JSON hợp lệ; các phần còn đọc được vẫn được hiển thị."; "Kiểm tra log và lưu bản gốc trước khi xử lý.") else empty end),
   (if ($snapshots|length)>0 and ($matching|length)==0 then warn("other_snapshot_scope"; "Snapshot toàn kho thuộc host/bộ nguồn khác."; "Không dùng chúng để kết luận cấu hình hiện tại đã được sao lưu.") else empty end),
   (if $scheduler.manager!="reachable" then warn("systemd_unavailable"; "Không truy vấn được systemd user manager hoặc chưa có systemctl."; "Dùng phiên đăng nhập Ubuntu phù hợp; các phần thông tin kho vẫn được hiển thị.") elif $scheduler.timer.state!="waiting" then warn("timer_not_waiting"; "Timer chưa được cài/bật hoặc hiện không chờ lịch."; "Xem schedule status; chỉ chủ động enable khi cần.") else empty end),
   (if $scheduler.service.state=="failed" then warn("service_failed"; "Lần chạy service gần nhất thất bại."; "Xem journalctl --user -u backupctl.service và audit đúng cấu hình.") else empty end),
   (if $scheduler.timer.load_state=="loaded" then warn("timer_scope_unverified"; "Timer là unit chung của người dùng; chưa chứng minh nó trỏ tới cấu hình đang xem."; "Đối chiếu systemctl --user cat backupctl.service; không suy ra độ mới từ trạng thái service.") else empty end)
 ]
}
