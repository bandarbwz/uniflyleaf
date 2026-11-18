import {attachTilt} from './tilt';
document.querySelectorAll<HTMLElement>('#about .about-card').forEach(card=>{const slot=document.createElement('div');slot.className='tilt-slot';card.before(slot);slot.append(card);attachTilt(slot,card)});
