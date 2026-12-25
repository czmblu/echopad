package io.github.czmblu.echopad;

/** Password of the Security tab: hash, wrong tries, waits. Runs on the PC, see tests/run.sh. */
public class LockTest {
    static int n;
    static void ok(String what, boolean v) { n++; System.out.println((v ? "ok   " : "FAIL ") + what); if (!v) System.exit(1); }

    public static void main(String[] a) {
        String h = Lock.make("4711");
        ok("right password", Lock.matches(h, "4711"));
        ok("wrong password", !Lock.matches(h, "4712") && !Lock.matches(h, "47110") && !Lock.matches(h, ""));
        ok("password not readable in what is saved", !h.contains("4711:") && !h.endsWith("4711"));
        ok("same password, different hash", !h.equals(Lock.make("4711")));
        ok("nothing saved = nothing opens", !Lock.matches("", "") && !Lock.matches("", "1234"));
        ok("length and digits", Lock.valid("1234") && Lock.valid("1234567890") && !Lock.valid("123") && !Lock.valid("12345678901") && !Lock.valid("12a4") && !Lock.valid(null));
        Lock l = new Lock();
        long t = 1000;
        for (int i = 0; i < 4; i++) l.check(h, "0000", t);
        ok("4 wrong tries: no wait", l.pause(t) == 0);
        l.check(h, "0000", t);
        ok("5th: 30 s", l.pause(t) == 30);
        ok("right password refused while waiting", !l.check(h, "4711", t + 10_000));
        t += 30_000;
        l.check(h, "0000", t);
        ok("6th: 1 minute", l.pause(t) == 60);
        for (int i = 0; i < 20; i++) { t += 600_000; l.check(h, "0000", t); }
        ok("never more than 10 minutes", l.pause(t) == 600);
        t += 600_000;
        ok("right password after the wait", l.check(h, "4711", t));
        ok("then it starts from zero", l.fails() == 0 && l.pause(t) == 0);
        System.out.println(n + " checks passed");
    }
}
