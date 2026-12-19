// Same immutable offline script for both actual UI versions. Labels are verified catalogue metadata, not evidence.
window.protocolConfirmedNoteCases=Object.freeze({
  base:"1694aa88bdc5bd7f0daf5478a8223cabc869acd6",
  positives:[
    ["PMC10169374","1","Sec4","Study population · Sec4"],
    ["PMC10169374","1","Sec5","Study outcomes · Sec5"],
    ["PMC12335778","1","Sec4","Objectives and endpoints / Endpoints · Sec4"],
    ["PMC12335778","1","Sec8","Study population / Inclusion criteria · Sec8"]
  ],
  roleCases:[
    ["planned","protocol-plan",true,true],
    ["unspecified","",true,false],
    ["observed","observed-results",true,false]
  ],
  invalidate:[
    "source","version","new-query-input","new-query-submit","mode","global-reset",
    "chapter-change","forged-chapter","forged-source-on-confirm","role-change","cancel"
  ],
  preconditions:"Select source/version and manually choose chapter in both. The baseline intentionally has no separate confirm or role input; compatibility includes its original manual-selection behavior.",
  outcomeScope:"Count a visible read-only navigation note only. Compare exact count, visible exact locations, handoff and original JSON bytes before and after each arm. No evidence verification, clipboard use or human timing."
});
