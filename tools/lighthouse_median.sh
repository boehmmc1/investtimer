#!/bin/bash
# lighthouse_median.sh <url> <name> <laeufe> [desktop]: Lighthouse Leistung mehrmals, je Lauf und Median (Ausgabe in $NACH)
U=$1; N=$2; L=$3; D=$4; DIR=${NACH:-$(dirname "$0")}
for i in $(seq 1 $L); do
  CHROME_PATH=/usr/bin/google-chrome PATH=/opt/node22/bin:$PATH timeout 180 nice -n 10 /opt/investtimer-qa/node_modules/.bin/lighthouse "$U" --quiet --output=json --output-path=$DIR/$N-$i.json \
    "--chrome-flags=--headless=new --no-sandbox" --only-categories=performance ${D:+--preset=desktop} >/dev/null 2>&1
done
python3 - "$DIR" "$N" "$L" <<'P'
import json,sys,statistics
d,n,l=sys.argv[1],sys.argv[2],int(sys.argv[3]); r=[]
for i in range(1,l+1):
    try: j=json.load(open("%s/%s-%d.json"%(d,n,i)))
    except Exception: continue
    a=j["audits"]; r.append((round(j["categories"]["performance"]["score"]*100),a["first-contentful-paint"]["numericValue"],a["largest-contentful-paint"]["numericValue"],a["total-blocking-time"]["numericValue"],a["cumulative-layout-shift"]["numericValue"],a["total-byte-weight"]["numericValue"]))
for x in r: print(n,"Leistung %d FCP %.2f s LCP %.2f s TBT %d ms CLS %.3f Gewicht %d KiB"%(x[0],x[1]/1000,x[2]/1000,x[3],x[4],x[5]/1024))
if r: print(n,"MEDIAN Leistung",statistics.median([x[0] for x in r]),"LCP %.2f s"%(statistics.median([x[2] for x in r])/1000),"TBT %d ms"%statistics.median([x[3] for x in r]),"Gewicht %d KiB"%(statistics.median([x[5] for x in r])/1024))
P
