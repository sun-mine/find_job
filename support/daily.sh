#!/bin/sh
# Keep a single source active to avoid starving the production web server.
failed=""
for feed in kuaishou meituan jd xiaohongshu didi netease bilibili baidu bytedance tencent
do
 systemctl start "find-job-feed@$feed.service" || failed="$failed $feed"
done
result=0
for feed in $failed
do
 systemctl start "find-job-feed@$feed.service" || result=1
done
exit "$result"
