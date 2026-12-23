#!/usr/bin/env bash
# Cập nhật app lên image mới nhất trên GHCR. Dữ liệu nằm trong volume nên được giữ nguyên.
# Nếu bản mới không chạy được, script tự đưa container cũ trở lại.
#
#   ./update-viettel.sh           cập nhật nếu có bản mới
#   ./update-viettel.sh --force   tạo lại container dù image không đổi
#
# Đổi được bằng biến môi trường: IMAGE, NAME, VOLUME, BIND, VIETTEL_AI_BASE_URL,
# SKILLHUB_URL (kho skill cho mục Skill Hub, mặc định là kho công khai của iFlytek; đặt rỗng để tắt),
# SKILLHUB_TOKEN (nếu kho cần đăng nhập),
# LANGSMITH_API_KEY (ghi nội dung chat sang LangSmith; đặt rỗng để tắt) và các biến LANGSMITH_* khác trong .env.example.
# Có thể ghi sẵn các biến này vào file .env.viettel cạnh script. Đổi giá trị thì chạy lại với --force.
set -euo pipefail

# Giá trị riêng của máy này, mỗi dòng một TÊN=giá trị. Git bỏ qua file này nên có thể để key ở đây.
# Biến đặt sẵn trong terminal được ưu tiên hơn.
ENV_FILE="$(dirname "$0")/.env.viettel"
if [ -f "$ENV_FILE" ]; then
	while IFS= read -r line || [ -n "$line" ]; do
		key="${line%%=*}" value="${line#*=}"
		if [[ "$line" =~ ^[A-Z][A-Z0-9_]*= ]] && [ -z "${!key+set}" ]; then
			case "$value" in \'*\' | \"*\") value="${value:1:${#value}-2}" ;; esac
			export "$key=$value"
		fi
	done <"$ENV_FILE"
fi

IMAGE="${IMAGE:-ghcr.io/tung1099/open-webui:feat-viettel-otp-gateway-login}"
NAME="${NAME:-open-webui-viettel}"
VOLUME="${VOLUME:-open-webui-viettel}"
BIND="${BIND:-127.0.0.1:3000}"
VIETTEL_AI_BASE_URL="${VIETTEL_AI_BASE_URL:-https://agent.viettelai.vn/v1}"
WAIT_SECONDS="${WAIT_SECONDS:-300}"
BACKUP="$NAME-old"

force=false
case "${1:-}" in
	'') ;;
	--force) force=true ;;
	*) echo "Cách dùng: $0 [--force]" >&2; exit 2 ;;
esac

export PATH="$PATH:/usr/local/bin:$HOME/.orbstack/bin"
fail() { echo "✗ $*" >&2; exit 1; }
exists() { docker container inspect "$1" >/dev/null 2>&1; }
build_of() {
	docker image inspect "$1" --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null |
		sed -n 's/^WEBUI_BUILD_HASH=//p' | cut -c1-9
}

command -v docker >/dev/null || fail 'Chưa cài Docker.'
docker info >/dev/null 2>&1 || fail 'Docker chưa chạy. Hãy mở OrbStack hoặc Docker Desktop rồi thử lại.'
exists "$BACKUP" && fail "Còn container $BACKUP từ lần cập nhật trước. Hãy kiểm tra và xử lý nó trước."

echo '→ Tải image mới nhất'
docker pull "$IMAGE" || fail 'Không tải được image. App hiện tại không bị thay đổi.'
new_id=$(docker image inspect "$IMAGE" --format '{{.Id}}')
build=$(build_of "$IMAGE")

old_id='' was_running=false
if exists "$NAME"; then
	old_id=$(docker container inspect "$NAME" --format '{{.Image}}')
	was_running=$(docker container inspect "$NAME" --format '{{.State.Running}}')
fi
if [ "$old_id" = "$new_id" ] && [ "$was_running" = true ] && [ "$force" = false ]; then
	echo "✓ Đang chạy bản mới nhất ($build), không cần thay."
	exit 0
fi

replacing=false
rollback() {
	status=$?
	trap - EXIT
	if [ "$replacing" = true ]; then
		echo '✗ Chưa cập nhật được.' >&2
		if exists "$BACKUP" || [ -z "$old_id" ]; then
			echo 'Log cuối của bản mới:' >&2
			docker logs --tail 20 "$NAME" >&2 || true
		fi
		if exists "$BACKUP"; then
			echo '→ Đưa container cũ trở lại' >&2
			docker rm -f "$NAME" >/dev/null 2>&1 || true
			docker rename "$BACKUP" "$NAME"
		fi
		[ "$was_running" = false ] || docker start "$NAME" >/dev/null
		[ "$status" -ne 0 ] || status=1
	fi
	exit "$status"
}
trap rollback EXIT
trap 'exit 130' INT TERM

# Không đặt thì giữ giá trị container cũ đang dùng, kể cả khi nó rỗng.
env_of() { docker container inspect "$NAME" --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null | sed -n "s/^$1=//p"; }
has_env() { docker container inspect "$NAME" --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null | grep "^$1=" >/dev/null; }
if [ -z "${SKILLHUB_URL+set}" ]; then
	if has_env SKILLHUB_URL; then SKILLHUB_URL=$(env_of SKILLHUB_URL); else SKILLHUB_URL=https://skill.xfyun.cn; fi
fi
export SKILLHUB_URL
export SKILLHUB_TOKEN="${SKILLHUB_TOKEN-$(env_of SKILLHUB_TOKEN)}"
langsmith_env=()
for var in LANGSMITH_{API_KEY,PROJECT,ENDPOINT,WORKSPACE_ID,TRACING,HIDE_INPUTS,HIDE_OUTPUTS}; do
	[ -n "${!var+set}" ] || printf -v "$var" '%s' "$(env_of "$var")"
	[ -n "${!var}" ] || continue
	export "${var?}"
	langsmith_env+=(-e "$var")
done

echo "→ Thay container bằng bản $build"
replacing=true
if [ -n "$old_id" ]; then
	# Giữ khóa đăng nhập của container cũ để không bị đăng xuất.
	if [ "$was_running" = true ]; then
		docker exec "$NAME" sh -c '[ -e data/.webui_secret_key ] || [ ! -f .webui_secret_key ] ||
			{ cp .webui_secret_key data/ && chmod 600 data/.webui_secret_key; }' ||
			echo '! Không chép được khóa đăng nhập, có thể phải đăng nhập lại.' >&2
		docker stop "$NAME" >/dev/null
	fi
	docker rename "$NAME" "$BACKUP"
fi
docker run -d --name "$NAME" --restart always \
	-p "$BIND:8080" \
	--add-host=host.docker.internal:host-gateway \
	-v "$VOLUME:/app/backend/data" \
	-e VIETTEL_AI_BASE_URL="$VIETTEL_AI_BASE_URL" \
	-e WEBUI_SECRET_KEY_FILE=/app/backend/data/.webui_secret_key \
	-e SKILLHUB_URL -e SKILLHUB_TOKEN \
	${langsmith_env[@]+"${langsmith_env[@]}"} \
	"$IMAGE" >/dev/null

echo '→ Đợi app khởi động'
deadline=$((SECONDS + WAIT_SECONDS))
until docker exec "$NAME" curl -sf -m 3 http://localhost:8080/health >/dev/null 2>&1; do
	[ "$(docker container inspect "$NAME" --format '{{.State.Status}} {{.RestartCount}}')" = 'running 0' ] || exit 1
	[ "$SECONDS" -lt "$deadline" ] || exit 1
	sleep 2
done
replacing=false

if [ -n "$old_id" ]; then
	docker rm "$BACKUP" >/dev/null
	# Chỉ dọn image của bản vừa thay; Docker tự từ chối nếu còn container khác dùng.
	[ "$old_id" = "$new_id" ] || docker rmi "$old_id" >/dev/null 2>&1 || true
fi
echo "✓ Xong, đang chạy bản $build tại http://${BIND/127.0.0.1/localhost}"
