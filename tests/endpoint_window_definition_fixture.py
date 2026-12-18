"""Invented examples independent of the approved source papers."""
CASES=(
 ("The secondary endpoint is the proportion of participants with radiologic response within 4 months from enrollment.","radiologic_response","upper_window","enrollment",(None,4),None),
 ("The primary endpoint is the rate of participants with pCR at 6 months after postoperative irradiation.","pcr","exact_point","irradiation",(6,6),"postoperative"),
 ("The secondary endpoint is the rate of participants with pCR at most 5 months after preoperative irradiation.","pcr","upper_window","irradiation",(None,5),"preoperative"),
 ("The primary endpoint is 3-year iDFS.","idfs","endpoint_horizon",None,(None,3),None),
 ("The secondary endpoint is 9-month radiologic response.","radiologic_response","endpoint_horizon",None,(None,9),None),
)
REJECT=(
 "The primary endpoint was the proportion of participants with pCR at 6 months after irradiation.",
 "The primary endpoint is the rate of participants with pCR was 50% at 6 months after irradiation.",
 "The primary endpoint is the rate of participants with pCR at about 6 months after irradiation.",
 "The primary endpoint is the rate of participants with pCR at 6 months after irradiation or surgery.",
 "The primary endpoint is the rate of participants with pCR at 6 months after study treatment.",
 "The primary endpoint is the rate of participants with pCR at 6 months after irradiation and of participants with iDFS.",
 "The primary endpoint is not the rate of participants with pCR at 6 months after irradiation.",
 "The primary endpoint is the rate of participants with pCR at 6 months after irradiation, if assessed.",
 "The primary endpoint is the rate of patients with pCR. At 6 months after irradiation.",
 "The primary endpoint is a 3-year follow-up.",
 "The primary endpoint is 3-year iDFS from surgery.",
 "The secondary endpoint is 3-year iDFS and pCR.",
 "The primary endpoint is 3-year pCR; the rate was observed.",
 "The historical primary endpoint is 3-year iDFS.",
 "For the primary endpoint we expect 3-year iDFS.",
 "The primary endpoint is 3.5-year iDFS.",
)
