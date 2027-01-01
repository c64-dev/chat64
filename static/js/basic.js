(() => {
  "use strict";

  class BasicError extends Error {}

  function tokenize(expression) {
    const tokens = [];
    const pattern = /\s+|(?:\d+(?:\.\d*)?|\.\d+)|(?:"(?:[^"]|"")*")|(?:[A-Za-z][A-Za-z0-9]*\$?)|(?:<=|>=|<>|[()+\-*/^=<>])/y;
    let index = 0;
    while (index < expression.length) {
      pattern.lastIndex = index;
      const match = pattern.exec(expression);
      if (!match) throw new BasicError(`SYNTAX ERROR IN ${expression.slice(index).trim().toUpperCase()}`);
      index = pattern.lastIndex;
      const value = match[0];
      if (!/^\s+$/.test(value)) tokens.push(value);
    }
    tokens.push("<END>");
    return tokens;
  }

  function parseExpression(expression, variables) {
    const tokens = tokenize(expression);
    let index = 0;
    const precedence = { "=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "+": 2, "-": 2, "*": 3, "/": 3, "^": 4 };

    function primary() {
      const token = tokens[index++];
      if (token === "<END>") throw new BasicError("SYNTAX ERROR");
      if (token === "(" ) {
        const value = binary(0);
        if (tokens[index++] !== ")") throw new BasicError("MISSING )");
        return value;
      }
      if (token === "+" || token === "-") {
        const value = primary();
        if (typeof value !== "number") throw new BasicError("TYPE MISMATCH");
        return token === "-" ? -value : value;
      }
      if (token.startsWith('"')) return token.slice(1, -1).replace(/""/g, '"');
      if (/^(?:\d|\.)/.test(token)) return Number(token);
      if (/^[A-Za-z]/.test(token)) {
        const name = token.toUpperCase();
        if (!(name in variables)) return name.endsWith("$") ? "" : 0;
        return variables[name];
      }
      throw new BasicError("SYNTAX ERROR");
    }

    function binary(minPrecedence) {
      let left = primary();
      while (precedence[tokens[index]] >= minPrecedence) {
        const operator = tokens[index++];
        const operatorPrecedence = precedence[operator];
        const right = binary(operatorPrecedence + (operator === "^" ? 0 : 1));
        if (operator === "+" && (typeof left === "string" || typeof right === "string")) {
          if (typeof left !== "string" || typeof right !== "string") throw new BasicError("TYPE MISMATCH");
          left += right;
        } else if (["=", "<>", "<", ">", "<=", ">="].includes(operator)) {
          if (typeof left !== typeof right) throw new BasicError("TYPE MISMATCH");
          left = operator === "=" ? left === right
            : operator === "<>" ? left !== right
              : operator === "<" ? left < right
                : operator === ">" ? left > right
                  : operator === "<=" ? left <= right : left >= right;
          left = left ? -1 : 0;
        } else {
          if (typeof left !== "number" || typeof right !== "number") throw new BasicError("TYPE MISMATCH");
          if (operator === "+") left += right;
          else if (operator === "-") left -= right;
          else if (operator === "*") left *= right;
          else if (operator === "/") {
            if (right === 0) throw new BasicError("DIVISION BY ZERO");
            left /= right;
          } else if (operator === "^") left **= right;
        }
      }
      return left;
    }

    const result = binary(1);
    if (tokens[index] !== "<END>") throw new BasicError("SYNTAX ERROR");
    return result;
  }

  function splitStatements(source) {
    const parts = [];
    let start = 0;
    let quoted = false;
    for (let i = 0; i < source.length; i += 1) {
      if (source[i] === '"') {
        if (quoted && source[i + 1] === '"') { i += 1; continue; }
        quoted = !quoted;
      } else if (source[i] === ":" && !quoted) {
        parts.push(source.slice(start, i).trim());
        start = i + 1;
      }
    }
    parts.push(source.slice(start).trim());
    return parts.filter(Boolean);
  }

  function splitPrintArguments(source) {
    const parts = [];
    let start = 0;
    let quoted = false;
    let depth = 0;
    for (let i = 0; i < source.length; i += 1) {
      const char = source[i];
      if (char === '"') {
        if (quoted && source[i + 1] === '"') { i += 1; continue; }
        quoted = !quoted;
      } else if (!quoted && char === "(") depth += 1;
      else if (!quoted && char === ")") depth -= 1;
      else if (!quoted && depth === 0 && (char === "," || char === ";")) {
        parts.push({ expression: source.slice(start, i).trim(), separator: char });
        start = i + 1;
      }
    }
    parts.push({ expression: source.slice(start).trim(), separator: "" });
    return parts;
  }

  class BasicRuntime {
    constructor() {
      this.program = new Map();
      this.variables = Object.create(null);
      this.outputBuffer = "";
      this.stopRequested = false;
    }

    storeLine(number, source) {
      if (number < 0 || number > 63999) throw new BasicError("BAD LINE NUMBER");
      if (!source.trim()) this.program.delete(number);
      else this.program.set(number, source.trim());
      return number;
    }

    list() {
      return [...this.program.entries()].sort((a, b) => a[0] - b[0]).map(([number, source]) => `${number} ${source.toUpperCase()}`);
    }

    clear() {
      this.program.clear();
      this.variables = Object.create(null);
      this.outputBuffer = "";
    }

    executeImmediate(source) {
      const savedProgram = this.program;
      this.program = new Map([[0, source]]);
      const result = this.run(true);
      this.program = savedProgram;
      return result;
    }

    requestStop() {
      this.stopRequested = true;
    }

    async run(preserveVariables = false, onOutput = null) {
      const lines = [...this.program.entries()].sort((a, b) => a[0] - b[0]);
      if (!lines.length) {
        if (onOutput) onOutput("NOTHING TO RUN");
        return { output: onOutput ? [] : ["NOTHING TO RUN"], error: null };
      }
      if (!preserveVariables) this.variables = Object.create(null);
      this.stopRequested = false;
      this.outputBuffer = "";
      const output = [];
      const lineIndex = new Map(lines.map(([number], index) => [number, index]));
      const loops = [];
      let pc = 0;
      let steps = 0;
      let error = null;
      let stopped = false;
      const emit = (line = this.outputBuffer) => {
        if (onOutput) onOutput(line);
        else output.push(line);
        this.outputBuffer = "";
      };
      const assign = (source) => {
        const match = /^([A-Za-z][A-Za-z0-9]*\$?)\s*=\s*(.+)$/i.exec(source);
        if (!match) throw new BasicError("SYNTAX ERROR");
        const name = match[1].toUpperCase();
        const value = parseExpression(match[2], this.variables);
        if (name.endsWith("$") !== (typeof value === "string")) throw new BasicError("TYPE MISMATCH");
        this.variables[name] = value;
      };

      try {
        while (pc < lines.length) {
          if (this.stopRequested) {
            stopped = true;
            break;
          }
          if (++steps > 100000) throw new BasicError("PROGRAM TOO COMPLEX");
          const [, source] = lines[pc];
          let jumped = false;
          const statements = splitStatements(source);
          for (let statementIndex = 0; statementIndex < statements.length; statementIndex += 1) {
            const statement = statements[statementIndex];
            if (/^REM(?:\s|$)/i.test(statement)) break;
            if (/^END$/i.test(statement) || /^STOP$/i.test(statement)) { pc = lines.length; jumped = true; break; }
            if (/^PRINT/i.test(statement) || statement === "?") {
              const body = statement === "?" ? "" : statement.replace(/^PRINT\s*/i, "");
              if (!body) { emit(); continue; }
              const args = splitPrintArguments(body);
              for (const part of args) {
                if (part.expression) {
                  const value = parseExpression(part.expression, this.variables);
                  this.outputBuffer += String(value);
                }
                if (part.separator === ",") this.outputBuffer += "    ";
                if (this.outputBuffer.length >= 1000) emit();
              }
              if (!/[;,]\s*$/.test(body)) emit();
              continue;
            }
            if (/^LET\s+/i.test(statement)) { assign(statement.replace(/^LET\s+/i, "")); continue; }
            if (/^[A-Za-z][A-Za-z0-9]*\$?\s*=/.test(statement)) { assign(statement); continue; }
            const goto = /^GOTO\s+(\d+)$/i.exec(statement);
            if (goto) {
              const destination = lineIndex.get(Number(goto[1]));
              if (destination === undefined) throw new BasicError("UNDEF'D STATEMENT");
              pc = destination;
              jumped = true;
              break;
            }
            const conditional = /^IF\s+(.+?)\s+THEN\s+(.+)$/i.exec(statement);
            if (conditional) {
              if (parseExpression(conditional[1], this.variables) !== 0) {
                const target = /^\d+$/.test(conditional[2]) ? `GOTO ${conditional[2]}` : conditional[2];
                const targetNumber = /^GOTO\s+(\d+)$/i.exec(target);
                if (targetNumber) {
                  const destination = lineIndex.get(Number(targetNumber[1]));
                  if (destination === undefined) throw new BasicError("UNDEF'D STATEMENT");
                  pc = destination;
                  jumped = true;
                  break;
                }
                statements.splice(statementIndex + 1, 0, target);
              }
              continue;
            }
            const forMatch = /^FOR\s+([A-Za-z][A-Za-z0-9]*)\s*=\s*(.+?)\s+TO\s+(.+?)(?:\s+STEP\s+(.+))?$/i.exec(statement);
            if (forMatch) {
              const variable = forMatch[1].toUpperCase();
              const start = parseExpression(forMatch[2], this.variables);
              const limit = parseExpression(forMatch[3], this.variables);
              const step = forMatch[4] ? parseExpression(forMatch[4], this.variables) : 1;
              if (![start, limit, step].every((value) => typeof value === "number") || step === 0) throw new BasicError("ILLEGAL QUANTITY");
              this.variables[variable] = start;
              loops.push({ variable, limit, step, body: pc + 1 });
              continue;
            }
            const nextMatch = /^NEXT(?:\s+([A-Za-z][A-Za-z0-9]*))?$/i.exec(statement);
            if (nextMatch) {
              const loop = loops[loops.length - 1];
              if (!loop || (nextMatch[1] && nextMatch[1].toUpperCase() !== loop.variable)) throw new BasicError("NEXT WITHOUT FOR");
              this.variables[loop.variable] += loop.step;
              if (loop.step > 0 ? this.variables[loop.variable] <= loop.limit : this.variables[loop.variable] >= loop.limit) {
                pc = loop.body;
                jumped = true;
                break;
              }
              loops.pop();
              continue;
            }
            throw new BasicError("SYNTAX ERROR");
          }
          if (!jumped) pc += 1;
          if (steps % 256 === 0) {
            await new Promise((resolve) => setTimeout(resolve, 0));
          }
        }
        if (this.outputBuffer) emit();
      } catch (caught) {
        error = caught instanceof BasicError ? caught.message : "?ERROR";
        if (this.outputBuffer) emit();
        emit(`?${error}`);
      }
      if (stopped) emit("BREAK");
      return stopped ? { output, error, stopped } : { output, error };
    }
  }

  window.Chat64Basic = { BasicRuntime, BasicError };
})();
