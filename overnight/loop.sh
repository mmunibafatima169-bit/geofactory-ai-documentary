#!/bin/bash
cd /root/geofactory-ai-documentary || exit 1
export PATH=/root/.local/bin:$PATH
LOG=overnight/loop.log
R=overnight/round.log
P="User so raha hai. Permission mat maango. Web search mat karo. Pehle overnight/TASK.md aur overnight/PROGRESS.md padho. Ek round me sirf ek task karo, jo pura nahi hua wahin se. Har reply me tool call karo. Sab tasks khatam hone par FINAL_REPORT.md aur overnight/DONE banao."
fails=0
for i in $(seq 1 40); do
  if [ -f overnight/DONE ]; then echo "DONE mili" >> $LOG; break; fi
  echo "=== round $i $(date)" >> $LOG
  start=$(date +%s); : > $R
  timeout 3000 fcc-codex exec -s danger-full-access -c 'approval_policy="never"' -c 'web_search="disabled"' "$P" > $R 2>&1 &
  pid=$!; last=0; since=$(date +%s)
  while kill -0 $pid 2>/dev/null; do
    sleep 30
    n=$(grep -c '^exec' $R)
    if [ "$n" != "$last" ]; then last=$n; since=$(date +%s); fi
    if [ $(( $(date +%s) - since )) -gt 600 ]; then
      echo "STUCK: 10 min se koi command nahi, kill" >> $LOG
      kill $pid; pkill -f "codex exec"; break
    fi
  done
  wait $pid 2>/dev/null
  grep -v 'web search' $R | tail -150 >> $LOG
  echo "exit=$? secs=$(( $(date +%s) - start ))" >> $LOG
  if [ $(( $(date +%s) - start )) -lt 30 ]; then fails=$((fails+1)); else fails=0; fi
  if [ $fails -ge 3 ]; then echo "3 baar jaldi fail, ruk gaya" >> $LOG; break; fi
  sleep 20
done
echo "LOOP KHATAM $(date)" >> $LOG
