
define i32 @core(i32 %b,i32 %operation,i32 %highest,i32 %consume) nounwind {
entry:
 %valid=icmp ult i32 %b,4
 br i1 %valid,label %live_battler,label %no
live_battler:
 %present0=call i32 inttoptr(i32 164999333 to i32(i32)*)(i32 %b)
 %present=icmp ne i32 %present0,0
 br i1 %present,label %state,label %no
state:
 %battle=load volatile i32,i32* inttoptr(i32 33702424 to i32*),align 4
 %hasbattle=icmp ne i32 %battle,0
 br i1 %hasbattle,label %read,label %no
read:
 %stateaddr=add i32 %battle,306
 %statep=inttoptr i32 %stateaddr to i16*
 %all16=load volatile i16,i16* %statep,align 2
 %all=zext i16 %all16 to i32
 %shift=shl i32 %b,2
 %shifted=lshr i32 %all,%shift
 %old=and i32 %shifted,15
 %stat=and i32 %old,7
 %energybit=and i32 %old,8
 %energy=icmp ne i32 %energybit,0
 %delta=mul i32 %b,88
 %mon=add i32 %delta,33702020
 %transformaddr=add i32 %mon,82
 %transformp=inttoptr i32 %transformaddr to i8*
 %status=load volatile i8,i8* %transformp,align 1
 %transformbit=and i8 %status,32
 %normal=icmp eq i8 %transformbit,0
 br i1 %normal,label %ability,label %no
ability:
 %abilityoffset=shl i32 %b,1
 %abilityaddr=add i32 %abilityoffset,33812480
 %abilityp=inttoptr i32 %abilityaddr to i16*
 %abilityid=load volatile i16,i16* %abilityp,align 2
 %proto=icmp eq i16 %abilityid,356
 %quark=icmp eq i16 %abilityid,357
 %isparadox=or i1 %proto,%quark
 br i1 %isparadox,label %field,label %no
field:
 br i1 %proto,label %sun,label %terrain
sun:
 %weatheractive=call i32 inttoptr(i32 164911957 to i32()*)()
 %weather=load volatile i16,i16* inttoptr(i32 33702860 to i16*),align 2
 %sunbits=and i16 %weather,2144
 %sunon=icmp ne i16 %sunbits,0
 %weatherok=icmp ne i32 %weatheractive,0
 br label %effective
terrain:
 %fieldaddr=add i32 %battle,212
 %fieldp=inttoptr i32 %fieldaddr to i32*
 %fields=load volatile i32,i32* %fieldp,align 4
 %electricbits=and i32 %fields,983040
 %electric=icmp ne i32 %electricbits,0
 br label %effective
effective:
 %rawfield=phi i1 [%sunon,%sun],[%electric,%terrain]
 %fieldvisible=phi i1 [%weatherok,%sun],[true,%terrain]
 %on=and i1 %rawfield,%fieldvisible
 %enabled=call i32 inttoptr(i32 164911805 to i32(i32,i32)*)(i32 %b,i32 0)
 %ok=icmp ne i32 %enabled,0
 %query=icmp eq i32 %operation,2
 br i1 %ok,label %condition,label %suppressed
suppressed:
 %preserve=or i1 %rawfield,%energy
 %readonly=or i1 %preserve,%query
 br i1 %readonly,label %no,label %clear
condition:
 %live=or i1 %energy,%on
 br i1 %query,label %read_stat,label %pending
read_stat:
 br i1 %live,label %cached_query,label %no
cached_query:
 %canread=icmp ne i32 %stat,0
 br i1 %canread,label %old_done,label %uncached_query
uncached_query:
 %queryfp=inttoptr i32 %highest to i32(i32)*
 %querystat=call i32 %queryfp(i32 %b)
 ret i32 %querystat
pending:
 %flagdelta=shl i32 %b,2
 %flagaddr0=add i32 %flagdelta,33702572
 %flagaddr=add i32 %flagaddr0,2
 %flagp=inttoptr i32 %flagaddr to i8*
 %flags=load volatile i8,i8* %flagp,align 1
 %pendingbit=and i8 %flags,128
 %notpending=icmp eq i8 %pendingbit,0
 %force=icmp eq i32 %operation,1
 %mayrun=or i1 %force,%notpending
 br i1 %mayrun,label %keep,label %no
keep:
 br i1 %energy,label %old_done,label %select_mode
old_done:
 ret i32 %stat
select_mode:
 br i1 %on,label %field_select,label %check_item
field_select:
 %cached=icmp ne i32 %stat,0
 br i1 %cached,label %old_done,label %choose_field
choose_field:
 %highestfp=inttoptr i32 %highest to i32(i32)*
 %fieldstat=call i32 %highestfp(i32 %b)
 br label %write
check_item:
 %consumptionallowed=icmp eq i32 %operation,0
 br i1 %consumptionallowed,label %item,label %idle_field
idle_field:
 br i1 %rawfield,label %no,label %clear
item:
 %effect=call i32 inttoptr(i32 165054117 to i32(i32,i32)*)(i32 %b,i32 1)
 %booster=icmp eq i32 %effect,225
 br i1 %booster,label %choose_item,label %idle_field
choose_item:
 %highestfp2=inttoptr i32 %highest to i32(i32)*
 %itemstat=call i32 %highestfp2(i32 %b)
 %itemstate=or i32 %itemstat,8
 br label %write
clear:
 br label %write
write:
 %new=phi i32 [%fieldstat,%choose_field],[%itemstate,%choose_item],[0,%clear]
 %needconsume=phi i1 [false,%choose_field],[true,%choose_item],[false,%clear]
 %mask=shl i32 15,%shift
 %inverse=xor i32 %mask,-1
 %rest=and i32 %all,%inverse
 %newshift=shl i32 %new,%shift
 %combined=or i32 %rest,%newshift
 %combined16=trunc i32 %combined to i16
 store volatile i16 %combined16,i16* %statep,align 2
 br i1 %needconsume,label %remove,label %written
remove:
 %consumefp=inttoptr i32 %consume to void(i32)*
 call void %consumefp(i32 %b)
 ret i32 %new
written:
 %result=and i32 %new,7
 ret i32 %result
no:
 ret i32 0
}
