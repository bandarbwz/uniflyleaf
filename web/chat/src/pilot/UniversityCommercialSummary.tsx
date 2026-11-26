export type CreditBalance={allocated:number;consumed:number;reserved:number;available:number;adjusted?:number;expired?:number};
export type SubscriptionSummary={status:string|null;plan_name?:string|null;starts_on?:string|null;ends_on?:string|null;
 contracted_student_seats:number|null;contracted_admin_seats:number|null;credits?:CreditBalance|null};
type SeatCategory={contracted:number|null;pilot_limit:number;effective_limit:number;occupied:number;reserved:number;available:number};
export type CommercialSeats={student:SeatCategory;administrator:SeatCategory};

export function CommercialDetails({subscription,seats}:{subscription?:SubscriptionSummary|null;seats?:CommercialSeats|null}){
 if(!subscription&&!seats)return null;
 const status=subscription?.status;
 const credits=subscription?.credits;
 return <>
  <dl className="pilot-platform-facts">
   <div><dt>Subscription status</dt><dd>{status?status[0].toUpperCase()+status.slice(1):"Not Configured"}</dd></div>
   {subscription&&<div><dt>Subscription plan</dt><dd>{subscription.plan_name??"Not recorded"}</dd></div>}
   <div><dt>Subscription duration</dt><dd>{subscription?.starts_on&&subscription.ends_on?
    subscription.starts_on+" through "+subscription.ends_on+" (MYT)":"Not Configured"}</dd></div>
  </dl>
  {seats&&<div className="pilot-platform-table"><table className="pilot-table">
   <caption>Seat capacity</caption><thead><tr><th scope="col">Role</th><th scope="col">Contracted</th><th scope="col">Pilot cap</th>
   <th scope="col">Effective cap</th><th scope="col">Occupied</th><th scope="col">Reserved</th><th scope="col">Available</th></tr></thead>
   <tbody>{(["student","administrator"] as const).map(role=><tr key={role}><th scope="row">{role==="student"?"Student":"Administrator"}</th>
    <td>{seats[role].contracted??"Not Configured"}</td><td>{seats[role].pilot_limit}</td><td>{seats[role].effective_limit}</td>
    <td>{seats[role].occupied}</td><td>{seats[role].reserved}</td><td>{seats[role].available}</td></tr>)}</tbody>
  </table></div>}
  {credits&&<dl className="pilot-platform-facts" aria-label="Commercial AI credits">
   <div><dt>Allocated AI credits</dt><dd>{credits.allocated}</dd></div>
   {credits.adjusted!==undefined&&<div><dt>Net credit adjustments</dt><dd>{credits.adjusted}</dd></div>}
   <div><dt>Consumed AI credits</dt><dd>{credits.consumed}</dd></div>
   <div><dt>Reserved AI credits</dt><dd>{credits.reserved}</dd></div>
   <div><dt>Available AI credits</dt><dd>{credits.available}</dd></div>
  </dl>}
 </>;
}
