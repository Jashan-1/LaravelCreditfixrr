<?php

use Illuminate\Support\Facades\Route;
use Modules\PaydownApi\Http\Controllers\PaydownApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('paydownapis', PaydownApiController::class)->names('paydownapi');
});
