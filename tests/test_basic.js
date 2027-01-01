const assert = require("node:assert/strict");

global.window = global;
require("../static/js/basic.js");
const { BasicRuntime } = global.Chat64Basic;

(async () => {
  const basic = new BasicRuntime();
  basic.storeLine(10, 'PRINT "HELLO, WORLD"');
  basic.storeLine(20, "FOR I=1 TO 3");
  basic.storeLine(30, "PRINT I;");
  basic.storeLine(40, "NEXT I");
  basic.storeLine(50, "PRINT");
  assert.deepEqual(basic.list(), [
    '10 PRINT "HELLO, WORLD"',
    "20 FOR I=1 TO 3",
    "30 PRINT I;",
    "40 NEXT I",
    "50 PRINT",
  ]);
  assert.deepEqual(await basic.run(), { output: ["HELLO, WORLD", "123"], error: null });

  const immediate = await basic.executeImmediate('PRINT "READY"');
  assert.deepEqual(immediate, { output: ["READY"], error: null });
  assert.equal(basic.program.size, 5);

  basic.clear();
  basic.storeLine(10, "A=2");
  basic.storeLine(20, "IF A=2 THEN PRINT \"YES\"");
  basic.storeLine(30, "END");
  basic.storeLine(40, "PRINT \"NO\"");
  assert.deepEqual(await basic.run(), { output: ["YES"], error: null });

  basic.clear();
  basic.storeLine(10, "PRINT 1/0");
  assert.deepEqual(await basic.run(), { output: ["?DIVISION BY ZERO"], error: "DIVISION BY ZERO" });

  const infinite = new BasicRuntime();
  infinite.storeLine(10, 'PRINT ""');
  infinite.storeLine(20, "GOTO 10");
  let streamedLines = 0;
  setTimeout(() => infinite.requestStop(), 10);
  const stopped = await infinite.run(false, () => { streamedLines += 1; });
  assert.equal(stopped.stopped, true);
  assert.equal(stopped.error, null);
  assert.ok(streamedLines > 0);

  console.log("BASIC runtime tests passed");
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
