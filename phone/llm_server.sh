# Работает внутри Termux: запускает llama-server с локальной моделью в фоне (OpenAI-совместимый API на 127.0.0.1:8080).
#   bash phone/llm_server.sh models/Qwen3-1.7B-Q8_0.gguf
# Только процессор: видеочип Adreno 660 недоступен — Android не пускает сторонние программы к драйверу OpenCL
# в /vendor (linker namespaces), а OpenCL-бэкенд llama.cpp и так рассчитан на Adreno 7xx+.
# -t 4 — по числу больших ядер Snapdragon 888 (1×X1 + 3×A78): 6 потоков почти не быстрее.
cd "$HOME/LemonadeAgent" || exit 1
model="$1"; shift
pkill -f llama-server 2>/dev/null; sleep 1
mkdir -p logs
# ключ доступа из .env: без него на 127.0.0.1:8080 мог бы постучаться любой сайт, открытый в браузере телефона
LOCAL_LLM_KEY=$(grep -E "^LOCAL_LLM_KEY=" .env | cut -d= -f2-)
nohup /system/bin/setsid llama-server -m "$model" --host 127.0.0.1 --port 8080 -c 8192 -t 4 --jinja \
  ${LOCAL_LLM_KEY:+--api-key "$LOCAL_LLM_KEY"} "$@" > logs/llm_server.log 2>&1 < /dev/null &
for i in $(seq 1 90); do
  curl -sf http://127.0.0.1:8080/health > /dev/null && { echo "llama-server готов: $model"; exit 0; }
  sleep 2
done
echo "llama-server не поднялся:"; tail -8 logs/llm_server.log; exit 1
