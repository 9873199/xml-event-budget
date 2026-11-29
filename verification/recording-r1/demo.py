import sys
from defusedxml import ElementTree as E
from defusedxml.common import ParseBudget,ParseBudgetExceeded
if sys.argv[-1]=="check":
 print("normal:",E.fromstring("<r>x</r>",budget=ParseBudget(max_text_chars=1)).text)
 try: E.fromstring("<r>abcdef</r>",budget=ParseBudget(max_text_chars=1))
 except ParseBudgetExceeded as ex: print("excess text rejected:",str(ex))
else:
 class NoData:
  def start(self,t,a): pass
  def end(self,t): pass
  def close(self): return None
 class NoStart:
  def data(self,t): pass
  def close(self): return None
 for label,target,budget,xml in [("no data callback",NoData(),ParseBudget(max_text_chars=1),"<r>abcdef</r>"),("no start callback",NoStart(),ParseBudget(max_elements=1),"<r><child/></r>")]:
  p=E.XMLParser(target=target,budget=budget)
  try: p.feed(xml);p.close();print(label+": accepted beyond limit")
  except ParseBudgetExceeded: print(label+": rejected")
