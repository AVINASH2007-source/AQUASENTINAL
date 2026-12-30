import ts from "typescript";
import { readFileSync, readdirSync } from "node:fs";

for (const file of ["vite.config.ts", ...readdirSync("src", {recursive:true})
  .filter(name => /\.tsx?$/.test(name)).map(name => "src/" + name)]) {
  const source = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true);
  function visit(node) {
    if (node.kind === ts.SyntaxKind.AnyKeyword || node.kind === ts.SyntaxKind.DebuggerStatement ||
        (ts.isBinaryExpression(node) && [ts.SyntaxKind.EqualsEqualsToken,
          ts.SyntaxKind.ExclamationEqualsToken].includes(node.operatorToken.kind) &&
          node.right.kind !== ts.SyntaxKind.NullKeyword)) {
      const { line } = source.getLineAndCharacterOfPosition(node.getStart());
      console.error(file + ":" + (line + 1) + " avoid explicit any, debugger and loose equality");
      process.exitCode = 1;
    }
    ts.forEachChild(node, visit);
  }
  visit(source);
}
