% The running example with one more property: a structural facet defined by a
% global constraint. The solution set is unchanged (the property is a function
% of `veh`); only the set of facets, and hence the weights, changes.
include "fleet.mzn";

var bool: alldiff_ACD ::facet("alldiff(A,C,D)", "customers A, C and D are on three different vans")
  = alldifferent([veh[A], veh[C], veh[D]]);
