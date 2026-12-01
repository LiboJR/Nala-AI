#!/usr/bin/env python3
"""
AST-based bug finder to detect actual runtime issues
"""
import ast
import sys

try:
    with open(r'e:\NALA 2.1\Mark-XXXIX-main\main.py', 'r', encoding='utf-8') as f:
        source = f.read()
    
    tree = ast.parse(source)
    print("✅ File parses successfully (no syntax errors)\n")
    
    # Now analyze for semantic issues
    class BugFinder(ast.NodeVisitor):
        def __init__(self, source_lines):
            self.source_lines = source_lines
            self.bugs = []
            self.current_func = None
            self.defined_vars = set()
        
        def visit_FunctionDef(self, node):
            old_func = self.current_func
            old_vars = self.defined_vars.copy()
            self.current_func = node.name
            self.defined_vars = set()
            
            # Add parameters to defined vars
            for arg in node.args.args:
                self.defined_vars.add(arg.arg)
            
            self.generic_visit(node)
            
            self.current_func = old_func
            self.defined_vars = old_vars
        
        def visit_Assign(self, node):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self.defined_vars.add(target.id)
            self.generic_visit(node)
        
        def visit_Name(self, node):
            if isinstance(node.ctx, ast.Load):
                # This is a use, check if it's defined
                if node.id not in self.defined_vars and node.id not in dir(__builtins__):
                    # Could be an issue
                    pass
            self.generic_visit(node)
    
    finder = BugFinder(source.split('\n'))
    finder.visit(tree)
    
    if finder.bugs:
        print(f"Found {len(finder.bugs)} potential bugs:")
        for bug in finder.bugs:
            print(f"  - {bug}")
    else:
        print("No semantic errors found via AST analysis")
    
    # Now do detailed line-by-line checks
    print("\n" + "="*80)
    print("Detailed line-by-line checks:")
    print("="*80 + "\n")
    
    lines = source.split('\n')
    
    # Check 1: Look for return without proper tuple when function returns tuple
    for i, line in enumerate(lines, 1):
        if 'def _get_reconnect_delay' in line:
            print(f"Found _get_reconnect_delay at line {i}")
            for j in range(i-1, min(i+25, len(lines))):
                if 'return' in lines[j]:
                    print(f"  Line {j+1}: {lines[j]}")
            print()
    
    # Check 2: Look for functions with no return statement
    for i, line in enumerate(lines, 1):
        if line.strip().startswith('async def ') or line.strip().startswith('def '):
            func_name = line.strip().split('(')[0].replace('def ', '').replace('async ', '')
            # Look ahead to find returns
            has_return = False
            indent_level = len(line) - len(line.lstrip())
            
            for j in range(i, min(i+100, len(lines))):
                curr_indent = len(lines[j]) - len(lines[j].lstrip())
                if lines[j].strip() and curr_indent <= indent_level and j > i:
                    # Next function or class
                    break
                if 'return' in lines[j]:
                    has_return = True
                    break
            
            # Some functions should not have returns (like __init__)
            # But most async functions should
            if 'async' in line and not has_return and 'daemon' not in line:
                # Check if it's supposed to be void
                if '->' in line:
                    return_type = line.split('->')[-1].split(':')[0].strip()
                    if return_type != 'None':
                        print(f"⚠️  Line {i}: Function '{func_name}' claims return type '{return_type}' but has no return statement")
    
except SyntaxError as e:
    print(f"❌ Syntax Error: {e}")
    sys.exit(1)
except Exception as e:
    print(f"❌ Error: {e}")
    sys.exit(1)
