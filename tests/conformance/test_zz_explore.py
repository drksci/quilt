def show(label, r):
    print(f"--- {label}: code={r.code}\nOUT:{r.out}ERR:{r.err}")


def test_explore(repo):
    q = repo.quilt
    show("body", repo.sh("body", "sed -i 's/x + 1/x + 10/' lib.py; echo '- body' >> CHANGES.md"))
    show("status", q("status"))
    show("merge body", q("merge", "body"))
    print(repo.git("status", "--porcelain"), repo.git("log", "--oneline", "--graph"))
    show("sig", repo.sh("sig", "sed -i 's/def alpha(x)/def alpha(x, y)/' lib.py"))
    show("status", q("status"))
    show("merge sig no check", q("merge", "sig"))
    show("sig2", repo.sh("sig2", "sed -i 's/def beta(x)/def beta(x, y)/' lib.py"))
    show("merge sig2 fail", q("merge", "sig2", "--check", "false"))
    show("merge sig2 ok", q("merge", "sig2", "--check", "true"))
    print(repo.git("branch"), repo.views(), repo.lock_refs())
    show("lock", q("lock", "CHANGES.md"))
    show("c1", repo.sh("c1", "echo - x >> CHANGES.md"))
    show("c1 again", repo.sh("c1", "echo - y >> CHANGES.md"))
    show("merge c1", q("merge", "c1"))
