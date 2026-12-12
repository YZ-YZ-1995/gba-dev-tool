
define i32 @process(i32 %action,i32 %a,i32 %b,i32 %c) nounwind {
entry:
 %base=load volatile i32,i32* inttoptr(i32 33702424 to i32*),align 4
 %present=icmp ne i32 %base,0
 br i1 %present,label %choose,label %no
choose:
 %ma=add i32 %base,305
 %mp=inttoptr i32 %ma to i8*
 %mode8=load volatile i8,i8* %mp,align 1
 %mode=zext i8 %mode8 to i32
 br label %record
record:
 %validtarget=icmp ult i32 %a,4
 %validstat1=icmp uge i32 %b,1
 %validstat2=icmp ule i32 %b,7
 %validstat=and i1 %validstat1,%validstat2
 %validamount=icmp ugt i32 %c,0
 %vr0=and i1 %validtarget,%validstat
 %vr1=and i1 %vr0,%validamount
 br i1 %vr1,label %record_loop_start,label %no
record_loop_start:
 %count8=load volatile i8,i8* inttoptr(i32 33701996 to i8*),align 1
 %count=zext i8 %count8 to i32
 %origin=and i32 %mode,3
 %statminus=add i32 %b,-1
 %shift=shl i32 %statminus,2
 %mask=shl i32 15,%shift
 %notmask=xor i32 %mask,-1
 %sourceposaddr=add i32 %a,33702006
 %sourceposp=inttoptr i32 %sourceposaddr to i8*
 %sourcepos8=load volatile i8,i8* %sourceposp,align 1
 %sourcepos=zext i8 %sourcepos8 to i32
 br label %record_loop
record_loop:
 %i=phi i32 [0,%record_loop_start],[%inext,%record_end]
 %more=icmp ult i32 %i,%count
 br i1 %more,label %record_battler,label %no
record_battler:
 %posaddr=add i32 %i,33702006
 %posp=inttoptr i32 %posaddr to i8*
 %pos8=load volatile i8,i8* %posp,align 1
 %pos=zext i8 %pos8 to i32
 %sidebits=xor i32 %pos,%sourcepos
 %side=and i32 %sidebits,1
 %opponent=icmp ne i32 %side,0
 br i1 %opponent,label %record_alive,label %record_end
record_alive:
 %alive=call i32 inttoptr(i32 164999333 to i32(i32)*)(i32 %i)
 %living=icmp ne i32 %alive,0
 br i1 %living,label %record_ability,label %record_end
record_ability:
 %ability=call i32 inttoptr(i32 164927417 to i32(i32,i32)*)(i32 %i,i32 365)
 %haveability=icmp ne i32 %ability,0
 %notabilitycopy=icmp ne i32 %origin,1
 %qa=and i1 %haveability,%notabilitycopy
 %bmoff=mul i32 %i,88
 %bmaddr=add i32 %bmoff,33702020
 %itemaddr=add i32 %bmaddr,46
 %itemp=inttoptr i32 %itemaddr to i16*
 %item16=load volatile i16,i16* %itemp,align 2
 %isitem=icmp eq i16 %item16,836
 %notitemcopy=icmp ne i32 %origin,2
 %checkitem=and i1 %isitem,%notitemcopy
 br i1 %checkitem,label %record_effect,label %record_flags
record_effect:
 %effect=call i32 inttoptr(i32 165054117 to i32(i32,i32)*)(i32 %i,i32 1)
 %haveitem=icmp eq i32 %effect,253
 br label %record_flags
record_flags:
 %qh=phi i1 [false,%record_ability],[%haveitem,%record_effect]
 %any=or i1 %qa,%qh
 br i1 %any,label %record_limit,label %record_end
record_limit:
 %rsbase=add i32 %bmaddr,24
 %rsaddr=add i32 %rsbase,%b
 %rsp=inttoptr i32 %rsaddr to i8*
 %rs=load volatile i8,i8* %rsp,align 1
 %contrary=call i32 inttoptr(i32 164927417 to i32(i32,i32)*)(i32 %i,i32 126)
 %iscontrary=icmp ne i32 %contrary,0
 %limit=select i1 %iscontrary,i8 0,i8 12
 %atlimit=icmp eq i8 %rs,%limit
 br i1 %atlimit,label %record_end,label %record_write
record_write:
 %wordoff=shl i32 %i,2
 %wordstart=add i32 %base,308
 %wordaddr=add i32 %wordstart,%wordoff
 %wordp=inttoptr i32 %wordaddr to i32*
 %old=load volatile i32,i32* %wordp,align 4
 %fieldshift=lshr i32 %old,%shift
 %field=and i32 %fieldshift,15
 %sum=add i32 %field,%c
 %toobig=icmp ugt i32 %sum,12
 %clamped=select i1 %toobig,i32 12,i32 %sum
 %newfield=shl i32 %clamped,%shift
 %kept=and i32 %old,%notmask
 %withfield=or i32 %kept,%newfield
 %aflag=select i1 %qa,i32 268435456,i32 0
 %hflag=select i1 %qh,i32 536870912,i32 0
 %bothflags=or i32 %aflag,%hflag
 %new=or i32 %withfield,%bothflags
 store volatile i32 %new,i32* %wordp,align 4
 br label %record_end
record_end:
 %inext=add i32 %i,1
 br label %record_loop
no:
 ret i32 0
}
