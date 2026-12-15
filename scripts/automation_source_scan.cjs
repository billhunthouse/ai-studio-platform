// Parse supplied frozen text only. Never load the target's tsconfig, imports or plugins.
const ts = require('typescript');
let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', chunk => { input += chunk; if (input.length > 4000000) process.exit(2); });
process.stdin.on('end', () => {
  const files = JSON.parse(input);
  const result = files.map(({ file, content }) => {
    const source = ts.createSourceFile(file, content, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
    const imports = {}, constants = {}, routes = [], endpoints = [];
    function unwrap(node) {
      while (node && (ts.isAsExpression(node) || ts.isParenthesizedExpression(node) || ts.isSatisfiesExpression(node))) node = node.expression;
      return node;
    }
    function literal(node) {
      node = unwrap(node);
      if (!node) return undefined;
      if (ts.isStringLiteralLike(node)) return node.text;
      if (ts.isNumericLiteral(node)) return Number(node.text);
      if (ts.isArrayLiteralExpression(node)) return node.elements.map(literal);
      if (ts.isObjectLiteralExpression(node)) {
        return Object.fromEntries(node.properties.filter(ts.isPropertyAssignment).map(p => [p.name.getText(source).replace(/^['"]|['"]$/g, ''), literal(p.initializer)]));
      }
      if (ts.isTemplateExpression(node)) {
        let text = node.head.text;
        for (const span of node.templateSpans) {
          if (!ts.isIdentifier(span.expression)) return undefined;
          text += '{' + span.expression.text + '}' + span.literal.text;
        }
        return text;
      }
      return undefined;
    }
    function objectProperty(node, name) {
      return node.properties.find(p => ts.isPropertyAssignment(p) && p.name.getText(source).replace(/^['"]|['"]$/g, '') === name)?.initializer;
    }
    function importPath(node) {
      let found;
      function walk(n) {
        if (ts.isCallExpression(n) && n.expression.kind === ts.SyntaxKind.ImportKeyword) found = literal(n.arguments[0]);
        ts.forEachChild(n, walk);
      }
      if (node) walk(node);
      return found;
    }
    function scanRoutes(nodes, parent = '', parents = []) {
      for (const node of nodes.elements) {
        if (!ts.isObjectLiteralExpression(node)) continue;
        const path = literal(objectProperty(node, 'path'));
        if (typeof path !== 'string') continue;
        const full = path.startsWith('/') ? path : parent.replace(/\/$/, '') + '/' + path;
        const component = importPath(objectProperty(node, 'component'));
        if (component) routes.push({ path: full, component, parents, name: literal(objectProperty(node, 'name')) });
        const children = objectProperty(node, 'children');
        if (children && ts.isArrayLiteralExpression(children)) scanRoutes(children, full, component ? [...parents, component] : parents);
      }
    }
    function visit(node) {
      if (ts.isImportDeclaration(node) && node.importClause) {
        const path = literal(node.moduleSpecifier), clause = node.importClause;
        if (clause.name) imports[clause.name.text] = path;
        if (clause.namedBindings && ts.isNamedImports(clause.namedBindings)) {
          for (const n of clause.namedBindings.elements) imports[n.name.text] = path;
        }
      }
      if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name)) {
        const value = literal(node.initializer);
        if (value !== undefined) constants[node.name.text] = value;
      }
      if (ts.isPropertyAssignment(node) && node.name.getText(source) === 'routes' && ts.isArrayLiteralExpression(node.initializer)) scanRoutes(node.initializer);
      if (ts.isFunctionDeclaration(node) && node.name) {
        const symbol = node.name.text;
        function findHttp(n) {
          if (ts.isCallExpression(n) && n.expression.getText(source) === 'http' && n.arguments[0] && ts.isObjectLiteralExpression(n.arguments[0])) {
            const object = n.arguments[0], url = literal(objectProperty(object, 'url')), method = literal(objectProperty(object, 'method'));
            const parameters = [];
            for (const p of node.parameters) {
              if (p.type && ts.isTypeLiteralNode(p.type)) {
                for (const m of p.type.members) if (m.name) parameters.push(m.name.getText(source));
              } else if (ts.isIdentifier(p.name)) parameters.push(p.name.text);
            }
            if (url && method) endpoints.push({ symbol, path: url, method, parameters });
          }
          ts.forEachChild(n, findHttp);
        }
        if (node.body) findHttp(node.body);
      }
      ts.forEachChild(node, visit);
    }
    visit(source);
    return { file, imports, constants, routes, endpoints };
  });
  process.stdout.write(JSON.stringify(result));
});
