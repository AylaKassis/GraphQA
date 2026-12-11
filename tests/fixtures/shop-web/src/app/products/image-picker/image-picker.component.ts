import { Component, output } from '@angular/core';

@Component({
  selector: 'app-image-picker',
  templateUrl: './image-picker.component.html',
})
export class ImagePickerComponent {
  readonly picked = output<unknown>();

  choose() {
    this.picked.emit({});
  }
}
