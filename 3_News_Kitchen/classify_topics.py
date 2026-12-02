"""
全量话题分类：用本地大模型（Ollama）给每篇新闻标 1–2 个话题
结果存到 data/topics.json，之后汉堡的配方、菜单页都从这个文件读。

运行（Ollama 要在运行）：
    cd 3_News_Kitchen
    python classify_topics.py                # 全部 433 篇，大约 10 分钟
    python classify_topics.py --redo         # 忽略已有结果，全部重新分

可以随时 Ctrl+C 中断：每 20 篇存一次盘，下次运行会从断点接着做。
只用 Python 自带的库。数据只发给本机的 Ollama（http://localhost:11434），不会离开这台电脑。
"""

import collections, datetime, json, sys, time, urllib.request
from pathlib import Path

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
MODEL = ARGS[0] if ARGS else "qwen3-coder:30b"
REDO = "--redo" in sys.argv
URL = "http://localhost:11434/api/chat"
HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUT = DATA / "topics.json"

# 话题表：名字 → (话题组, 给模型看的说明)
# 话题组决定汉堡里的食材：money 肉饼 / products 生菜 / infrastructure 芝士 / risk 番茄 / people 洋葱
TOPICS = {
    "Funding":       ("money", "a startup or company raising money, funding rounds, valuations, venture capital"),
    "IPO":           ("money", "going public, IPO filings, stock and share structure"),
    "Deals":         ("money", "acquisitions, mergers, partnerships, commercial deals between companies"),
    "Revenue":       ("money", "revenue, profit, costs, pricing, ads, subscriptions, whether AI makes money"),
    "Models":        ("products", "a new or updated AI model, benchmarks, model capabilities"),
    "Launches":      ("products", "a product or feature being launched or rolled out"),
    "Agents":        ("products", "AI agents, agentic products"),
    "Coding":        ("products", "AI coding tools, developer tools"),
    "Devices":       ("products", "hardware devices: glasses, wearables, phones, robots, cars"),
    "Consumer apps": ("products", "consumer-facing apps, shopping, assistants, social media features"),
    "Chips":         ("infrastructure", "AI chips, GPUs, compute supply, inference hardware"),
    "Data centers":  ("infrastructure", "data centers, energy and power supply for AI"),
    "Safety":        ("risk", "AI safety, risks, rogue AI behaviour, warnings, public worry or debate about where AI is going"),
    "Policy":        ("risk", "government, regulation, laws, courts, lawsuits"),
    "Security":      ("risk", "hacks, breaches, cyberattacks, vulnerabilities, spying, scams, deepfake fraud"),
    "China":         ("risk", "China or Chinese AI companies, US-China tension"),
    "Jobs":          ("people", "jobs, layoffs, hiring, how AI changes work"),
    "Exec moves":    ("people", "ONLY a named executive or researcher being hired, leaving, resigning or being fired"),
    "Creators":      ("people", "music, film, video creators, celebrities, copyright, training-data and scraping disputes"),
    "Other":         ("other", "none of the above fits"),
}
GROUP = {name: g for name, (g, _) in TOPICS.items()}


def ask(prompt):
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}], "stream": False,
            "format": "json", "options": {"temperature": 0, "num_ctx": 4096}}
    req = urllib.request.Request(URL, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.loads(resp.read())["message"]["content"]


def classify(article):
    topic_lines = "\n".join(f"- {name}: {desc}" for name, (_, desc) in TOPICS.items())
    prompt = (
        "You label tech news articles with topics.\n"
        f"Allowed topics:\n{topic_lines}\n\n"
        "Rules:\n"
        "1. 'main' = the ONE topic the article is mainly about.\n"
        "2. 'second' = another topic ONLY if a large part of the article is clearly about it too; otherwise use an empty string. Most articles have no second topic.\n"
        "3. Judge by what the story is about, not by single words. A database is not a data center. "
        "An opinion piece or interview about the AI industry is 'Safety' if it is about worries and risks, otherwise 'Other'. "
        "An AI feature inside an app is not 'Models' unless a new model is the news.\n"
        "4. If nothing fits, use 'Other'.\n"
        "Use only names from the list, spelled exactly. "
        'Answer as JSON: {"main": "...", "second": ""}\n\n'
        f"Title: {article['title']}\n"
        f"Summary: {article['excerpt']}\n"
        f"Opening: {article['body'][:400]}"
    )
    try:
        d = json.loads(ask(prompt))
    except json.JSONDecodeError:
        return {"main": "Other", "second": ""}
    main = d.get("main") if d.get("main") in TOPICS else "Other"
    second = d.get("second") if d.get("second") in TOPICS and d.get("second") not in (main, "Other") else ""
    return {"main": main, "second": second}


def week_start(date_str):
    d = datetime.date.fromisoformat(date_str)
    return str(d - datetime.timedelta(days=d.weekday()))        # 这一天所在周的周一


def main():
    keep = {str(i) for i in json.loads((DATA / "kitchen.json").read_text(encoding="utf-8"))["ids"]}
    rows = [json.loads(l) for l in (DATA / "articles.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if str(r["id"]) in keep]
    done = {} if REDO or not OUT.exists() else json.loads(OUT.read_text(encoding="utf-8"))
    todo = [r for r in rows if str(r["id"]) not in done]
    print(f"模型：{MODEL}   共 {len(rows)} 篇，已完成 {len(done)}，这次要分 {len(todo)} 篇")

    t0 = time.time()
    try:
        for k, a in enumerate(todo, 1):
            done[str(a["id"])] = classify(a)
            if k % 20 == 0 or k == len(todo):
                OUT.write_text(json.dumps(done, ensure_ascii=False, indent=0), encoding="utf-8")
                left = (time.time() - t0) / k * (len(todo) - k)
                print(f"  {k}/{len(todo)}   还需约 {left / 60:.1f} 分钟")
    except KeyboardInterrupt:
        OUT.write_text(json.dumps(done, ensure_ascii=False, indent=0), encoding="utf-8")
        print("\n已中断，进度已保存。再运行一次会接着做。")
        return
    except Exception as e:
        OUT.write_text(json.dumps(done, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"\n出错：{e}\n进度已保存。请确认 Ollama 在运行，再运行一次会接着做。")
        return

    # ---------- 汇总：每个话题多少篇；每周每个话题多少篇 ----------
    total = collections.Counter(); weekly = collections.defaultdict(collections.Counter); n_week = collections.Counter()
    two = 0
    for a in rows:
        lab = done[str(a["id"])]; w = week_start(a["date"]); n_week[w] += 1
        two += bool(lab["second"])
        for t in (lab["main"], lab["second"]):
            if t:
                total[t] += 1; weekly[w][t] += 1
    print(f"\n有第二话题的文章：{two}/{len(rows)}")
    print("\n各话题篇数（主话题和第二话题都算）：")
    for t, c in total.most_common():
        print(f"  {t:14} {GROUP[t]:15} {c}")
    weeks = sorted(n_week)
    print("\n每周各话题篇数：")
    print(" " * 16 + " ".join(w[5:] for w in weeks))
    print(" " * 9 + "总篇数 " + " ".join(f"{n_week[w]:5d}" for w in weeks))
    for t, _ in total.most_common():
        print(f"  {t:14}" + " ".join(f"{weekly[w][t]:5d}" for w in weeks))
    print(f"\n结果已保存到 {OUT}")


if __name__ == "__main__":
    main()
