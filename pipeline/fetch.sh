#!/bin/sh
# Download every source list into the folder given as $1.
mkdir -p "$1"; cd "$1"
G=https://raw.githubusercontent.com
# A list that fails to download keeps its previous copy, so one missing source never stops a refresh.
STATUS=fetch_status.tsv; : > "$STATUS.new"
# A download much smaller than the copy from the last few days is treated as cut short and not used.
get() {
  old=0; [ -f "$1" ] && old=$(wc -c < "$1" | tr -d ' ')
  if curl -sSf -m 90 -L -o "$1.new" "$G/$2" && [ -s "$1.new" ]; then
    new=$(wc -c < "$1.new" | tr -d ' ')
    if [ "$old" -gt 20000 ] && [ "$new" -lt $((old / 2)) ] && [ -z "$(find "$1" -mtime +3 2>/dev/null)" ]; then
      rm -f "$1.new"; echo "  $2 came back much smaller than before (kept the last copy)"; printf '%s\tshrunk\n' "$1" >> "$STATUS.new"
    else mv "$1.new" "$1"; printf '%s\tok\n' "$1" >> "$STATUS.new"; fi
  else rm -f "$1.new"; echo "  could not fetch $2 (kept the last copy)"; [ -f "$1" ] || : > "$1"; printf '%s\tfailed\n' "$1" >> "$STATUS.new"; fi
}
get simplify_intern.out SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json
get simplify_newgrad.out SimplifyJobs/New-Grad-Positions/dev/.github/scripts/listings.json
get vansh_intern.out vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json
get vansh_newgrad.out vanshb03/New-Grad-2027/dev/.github/scripts/listings.json
for r in SWE AI; do l=$(echo $r | tr A-Z a-z)
  get speedy_${l}.md speedyapply/2027-$r-College-Jobs/main/README.md
  get speedy_${l}_ng.md speedyapply/2027-$r-College-Jobs/main/NEW_GRAD_USA.md
  get speedy_${l}_intl.md speedyapply/2027-$r-College-Jobs/main/INTERN_INTL.md
  get speedy_${l}_ng_intl.md speedyapply/2027-$r-College-Jobs/main/NEW_GRAD_INTL.md
done
get negar.md negarprh/Canadian-Tech-Internships-2027/HEAD/README.md
get euro.md LorenzoLaCorte/european-tech-internships-2026/main/README.md
get nu_quant.md northwesternfintech/2027QuantInternships/main/README.md
get zshah.md zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships/main/README.md
get sndsh.md sndsh404/summer-2027-internships/main/README.md
get emj_us.md Emjumaev/FAANG-2027-Internships-Tracker/HEAD/README.md
get emj_eu.md Emjumaev/FAANG-2027-Internships-Tracker-Europe/HEAD/README.md
get frogg.md seun-ipaye/frogg-canadian-internships/HEAD/README.md
get krishi.md krishi-shah/Toronto-AI-ML-internship-radar/HEAD/README.md
get francklin.md Francklin9999/canada-internship/HEAD/README.md
get quantscraper.md quant-scraper/Quant-Internships-New-Grad-2027/HEAD/README.md
get aprameyak.md aprameyak/2027-tech-jobs/HEAD/README.md
get bobwillrule.md Bobwillrule/Canadian-Internship-List/HEAD/README.md
get ottawa.md Bhadri-Air/ottawa-internship/HEAD/README.md
get eurotech.md jordan-belfort-ai/European-Tech-Internships-2027/HEAD/README.md
get nihal.md nihalmohammed18/New-Grad-and-Internships-2027/HEAD/README.md
get babbling.md babblinglabs/Internships-2027/HEAD/README.md
get michelle.md michelleokolie/canada-tech-internships-summer-2027/HEAD/README.md
get mazen.md mazentalsam/Canada-CS-Internships-New-Grad/HEAD/README.md
get dw_uk.md dreamworkhq/Tech-Internships-2027/main/international/united-kingdom.md
get dw_ca.md dreamworkhq/Tech-Internships-2027/main/international/canada.md
get grind_uk.md grind-fyi/Software-Internships-UK/HEAD/README.md
get grind_ca.md grind-fyi/Software-Internships-Canada/HEAD/README.md
get grind_uk_ng.md grind-fyi/Software-NewGrad-UK/HEAD/README.md
get grind_ca_ng.md grind-fyi/Software-NewGrad-Canada/HEAD/README.md
# Found by the daily source scout (scout.py), 18 Dec 2026.
get internatlas.md sonak11/internatlas/HEAD/README.md
get notify_intl.md notify-careers/new-grad-2027-jobs-international/HEAD/README.md
get notify_ds_us.md notify-careers/summer-2027-data-science-internships-us/HEAD/README.md
get jobbie.md jobbie-bot/Summer-2027-Tech-Internships/HEAD/README.md
# Source scout, 19 Dec 2026 (read by AUTO_LISTS in build.py).
get zapply_ca_intern.md zapplyjobs/Canada-Internships-2027/HEAD/README.md
get zapply_ca_jobs.md zapplyjobs/Canada-Jobs-2027/HEAD/README.md
get applyguy_ng.md ApplyGuy/2027-New-Grad-Jobs/HEAD/README.md
get searchtern.md KSaifStack/SearchTern-Listings/HEAD/README.md
get cyber2027.md HackedRico/2027-cyber-jobs/HEAD/README.md
get dw_open.md dreamworkhq/Open-Tech-Internships-2027/HEAD/README.md
get qs_aiml.md quant-scraper/AI-ML-Internships-New-Grad-2027/HEAD/README.md
get cavlero_eu.md cavlero/Tech-Internships-Europe/HEAD/README.md
get ambicuity_ng.md ambicuity/New-Grad-Jobs/HEAD/README.md
get lampzi_ng_us.md lampzi/New-Grad-Jobs-US/HEAD/README.md
# Jobright's daily lists (source scout, 21 Dec 2026).
get jr_swe_intern.md jobright-ai/2026-Software-Engineer-Internship/HEAD/README.md
get jr_eng_intern.md jobright-ai/2026-Engineer-Internship/HEAD/README.md
get jr_data_intern.md jobright-ai/2026-Data-Analysis-Internship/HEAD/README.md
get jr_pm_intern.md jobright-ai/2026-Product-Management-Internship/HEAD/README.md
get jr_ba_intern.md jobright-ai/2026-Business-Analyst-Internship/HEAD/README.md
get jr_swe_ng.md jobright-ai/2026-Software-Engineer-New-Grad/HEAD/README.md
get jr_data_ng.md jobright-ai/2026-Data-Analysis-New-Grad/HEAD/README.md
# zapplyjobs new-grad lists (source scout, 26 Dec 2026).
get zapply_ng.md zapplyjobs/New-Grad-Jobs-2027/HEAD/README.md
get zapply_ng_swe.md zapplyjobs/New-Grad-Software-Engineering-Jobs-2027/HEAD/README.md
get zapply_ng_ds.md zapplyjobs/New-Grad-Data-Science-Jobs-2027/HEAD/README.md
get zapply_ng_hw.md zapplyjobs/New-Grad-Hardware-Engineering-Jobs-2027/HEAD/README.md
# InternScout per-field lists (source scout, 24 Dec 2026).
get iscout_swe.md bpmcginley/internships-every-major/HEAD/fields/software-engineering.md
get iscout_data.md bpmcginley/internships-every-major/HEAD/fields/data-science.md
get iscout_ml.md bpmcginley/internships-every-major/HEAD/fields/machine-learning-ai.md
get iscout_cyber.md bpmcginley/internships-every-major/HEAD/fields/cybersecurity.md
get iscout_hw.md bpmcginley/internships-every-major/HEAD/fields/hardware-engineering.md
get iscout_ee.md bpmcginley/internships-every-major/HEAD/fields/electrical-engineering.md
get iscout_pm.md bpmcginley/internships-every-major/HEAD/fields/product-management.md
get iscout_quant.md bpmcginley/internships-every-major/HEAD/fields/quantitative-finance.md
# Lists the hourly poller already read that were never shown on the site. 24 Dec 2026.
get zapply_us.md zapplyjobs/Internships-2027/HEAD/README.md
get zapply_ml.md zapplyjobs/awesome-ml-internships-2027/HEAD/README.md
get derec4.md DereC4/internships-and-newgrad/HEAD/README.md
get theoxiong.md TheoXiong7/Summer-2027-SWE-Internships/HEAD/README.md
get kevin2023.md kevin-2023-code/Summer-2027-Tech-Internships/HEAD/README.md
get resumax.md resumax/tech-internships/HEAD/README.md
get applyguy_i.md ApplyGuy/2027-Internships/HEAD/README.md
get simba.md Simba0315/tech-internships-2027/HEAD/README.md
get simonesiega.md simonesiega/european-tech-opportunities-2027/HEAD/README.md
get workopia_uk.md workopia/UK-Graduate-Jobs/HEAD/README.md
get workopia_us.md workopia/US-New-Grad-Internship-Jobs/HEAD/README.md
# Roles the career-site watcher (watch.py) found in the last 45 days, on its own branch.
get watch_new.json vpt-dev/claude-jobs/watch-data/new.json
# Every wanted role open now on the sites the watcher reads: from GitHub's runner, and Workday from the Mac.
get watch_roles.json vpt-dev/claude-jobs/watch-data/roles.json
get watch_roles_workday.json vpt-dev/claude-jobs/watch-data/roles_workday.json
# Feeds collected on their own branches: Indeed and LinkedIn searches, YC startups, Discord job posts, InternDock.
get jobspy.json vpt-dev/claude-jobs/jobspy-data/jobspy.json
get yc.json vpt-dev/claude-jobs/startups-data/yc.json
get discord.json vpt-dev/claude-jobs/discord-data/discord.json
get interndock.json vpt-dev/claude-jobs/interndock-data/interndock.json
# When each role was first seen, as the 30-minute refresh (refresh_fast.sh) last recorded it, on its own branch.
get seen_live.json vpt-dev/claude-jobs/site-data/first_seen.json
echo fetched
mv "$STATUS.new" "$STATUS"
